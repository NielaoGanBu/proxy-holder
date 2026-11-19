# 远程测速部署

网站保留订阅和数据库，由另一个 VPS 上的 mihomo 发起节点连接。两端控制入口均使用 `127.0.0.1:19097`。网站会把控制 API 地址写入生成的 mihomo 配置，两个端口需一致。

## 测速 VPS

1. 安装适合系统架构的 mihomo 到 `/opt/babel-speedcheck/mihomo`。创建无登录权限的 `babel-speedcheck` 服务账号和同名组，把 `/var/lib/babel-speedcheck` 设为该账号所有，权限为 `750`。
2. 把 `bootstrap.yaml` 安装为 `/var/lib/babel-speedcheck/config.yaml`，设为服务账号所有，权限为 `600`。用与网站数据库中 `mihomo_secret` 一致的值替换占位符。凭据通过加密链路传递，保存在服务器配置中。
3. 安装 `babel-speedcheck.service` 到 `/etc/systemd/system/`，运行 `sudo systemctl daemon-reload` 和 `sudo systemctl enable --now babel-speedcheck.service`。用 `ss -ltn` 确认端口只监听回环。
4. 创建专用转发账号（示例名 `babel-ssh-forward`），禁用密码登录和交互式 Shell。将网站侧隧道公钥加入该账户的 `authorized_keys`。使用 `restrict,port-forwarding,permitopen="127.0.0.1:19097",command="/usr/sbin/nologin"` 限定访问，并通过 sshd 的 `Match User` 把 `AllowTcpForwarding` 限定为 `local`、`AllowStreamLocalForwarding` 设为 `no`。用 `sshd -t` 检查配置后再重载 SSH 服务。

## 网站源站

1. 备份 `subhub.service`、现有测速配置和 SQLite 数据库。保留原本地测速服务，供回退使用。
2. 创建 `/etc/babel-shanghai`（`root:subhub`，权限 `750`），放入由 `subhub` 所有的专用密钥 `id_ed25519`（权限 `600`）以及已核对指纹的 `known_hosts`。创建 `tunnel.env` 并写入 `SHANGHAI_SSH_DESTINATION=babel-ssh-forward@checker.example.com`，用实际目标替换示例主机名。
3. 安装 `babel-shanghai-tunnel.service` 到 `/etc/systemd/system/`，重载 systemd 并启动该服务。从源站通过 `127.0.0.1:19097/version` 带鉴权验证上海端接口。隧道正常后启用开机自启。
4. 把 `restore.py` 安装到 `/etc/babel-shanghai/restore.py`（`root:root`，权限 `644`），把对应的 `.service` 和 `.timer` 安装到 `/etc/systemd/system/`。启用 `babel-shanghai-restore.timer`。远端 mihomo 重启并加载空测速组后，恢复任务会重新下发源站最近生成的节点配置。
5. 在维护窗口把 `50-shanghai-checker.conf` 安装到 `/etc/systemd/system/subhub.service.d/`。执行 `sudo systemctl daemon-reload` 和 `sudo systemctl restart subhub.service`。通过面板触发检测并核对上海侧实际发起连接，再检查订阅能正常拉取。

## 回退

移走 `subhub.service.d/50-shanghai-checker.conf`，重载 systemd 并重启 `subhub.service`。确认面板、节点状态和订阅恢复后，可停用 `babel-shanghai-restore.timer` 和 `babel-shanghai-tunnel.service`。

## 独立 TCP 探针

TCP 直测可独立于上面的远程 mihomo 使用。想把完整节点凭据只留在源站时，使用源站本地 mihomo，并在另一台 VPS 部署以下探针。已启用的远程 mihomo 仍会接收代理测速所需的完整配置，回退步骤见上节。

1. 在探针机器安装 Python 3，把 `app/tcp_probe.py` 安装为 `/opt/babel-tcp-probe/tcp_probe.py`，文件和目录由 root 所有。创建无 sudo 权限、禁止密码登录的专用 SSH 用户。该账号需要可执行强制命令的 Shell。
2. 给源站 `subhub` 用户准备独立的 SSH 密钥。探针机器的专用账号只授权该公钥，`authorized_keys` 行前缀使用 `restrict,command="/usr/bin/python3 -I /opt/babel-tcp-probe/tcp_probe.py"`。这条密钥只能运行探针。
3. 在源站创建 `/etc/babel-shanghai/tcp-probe.ssh.conf`。配置文件和固定指纹文件应由 root 管理，供 `subhub` 读取。专用私钥设为 `subhub` 所有，权限为 `600`。

   ```sshconfig
   Host babel-tcp-probe
       HostName checker.example.com
       User babel-tcp-probe
       IdentityFile /etc/babel-shanghai/tcp_ed25519
       IdentitiesOnly yes
       UserKnownHostsFile /etc/babel-shanghai/known_hosts
       GlobalKnownHostsFile /dev/null
       StrictHostKeyChecking yes
   ```

4. 在源站的 `subhub.service` drop-in 中设置 `Environment=SUBHUB_TCP_PROBE_SSH_CONFIG=/etc/babel-shanghai/tcp-probe.ssh.conf`，在维护窗口重载 systemd 并重启应用。移除此环境变量并重启即可停用 TCP 直测。

切换前可用空批次验证 SSH 密钥和探针入口，预期输出为 `[]`。

```bash
printf '%s\n' '{"targets":[],"timeout_ms":5000}' |
  sudo -u subhub ssh -F /etc/babel-shanghai/tcp-probe.ssh.conf -T babel-tcp-probe
```

探针在本地解析节点主机名，仅连接解析得到的公网单播地址，耗时从 TCP connect 开始计算。每轮每个不同的端点只连接一次。握手超时、拒绝连接或其他连接错误计入失败率，DNS 无结果和 SSH 探针不可用时跳过样本。
