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
