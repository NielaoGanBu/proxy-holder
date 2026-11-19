# 远程测速部署

网站保留订阅和数据库，节点测速由其他 VPS 上的 mihomo 发起，这样测出的是测速点到节点的延迟（比如放在国内，就是中国到节点的延迟）。网站最多接两个测速点：

| | 第一个测速点（例：上海） | 第二个测速点（例：北京） |
|---|---|---|
| 连接方式 | SSH 隧道，控制口两端都是 `127.0.0.1:19097` | Tailscale，控制口只监听测速 VPS 的 tailnet 地址 |
| 源站配置 | `SUBHUB_MIHOMO_API`、`SUBHUB_MIHOMO_DIR`（`50-shanghai-checker.conf`） | `SUBHUB_MIHOMO_API_BACKUP`（`60-second-checker.conf`） |
| 作用 | 在线状态、告警、「最近 30 次」以它为准 | 每轮一起测，节点页并排显示；第一个连不上或全部失败时，状态改以它为准 |

两种连接方式都可以用在任意一个测速点上，按测速 VPS 有没有 Tailscale 选。

网站会把各测速点的控制地址写进下发给它的 mihomo 配置（`external-controller`），所以测速 VPS 上监听的地址和端口必须和网站访问它用的完全一致。每轮测速前，网站发现某个测速内核刚重启（测速组里只有 `DIRECT`）会先重新下发节点配置，所以测速 VPS 只需要一份空的初始配置。

## 测速 VPS

1. 安装和源站同一版本的 mihomo 到 `/opt/babel-speedcheck/mihomo`（国内机器下载 GitHub 不稳定时，可以从源站复制并核对 sha256）。创建无登录权限的 `babel-speedcheck` 系统账号和同名组，把 `/var/lib/babel-speedcheck` 设为该账号所有，权限 `750`。
2. 把 `bootstrap.yaml` 安装为 `/var/lib/babel-speedcheck/config.yaml`，该账号所有，权限 `600`。`secret` 换成网站数据库里的 `mihomo_secret`。走 Tailscale 时，把 `external-controller` 改成这台 VPS 的 tailnet 地址，例如 `100.64.0.2:19097`。
3. 安装 systemd 单元并 `systemctl enable --now`：
   - SSH 隧道：`babel-speedcheck.service`。
   - Tailscale：`babel-speedcheck-tailnet.service`（装成 `babel-speedcheck.service`）。开机时 tailnet 地址可能还没就绪，它会一直重试直到绑定成功，并把内存限制在 300 MB。

   用 `ss -ltn` 确认 19097 只监听回环或 tailnet 地址。
4. 只有 SSH 隧道需要：创建专用转发账号（示例名 `babel-ssh-forward`），禁用密码登录和交互式 Shell，把源站隧道公钥加进它的 `authorized_keys`，前缀 `restrict,port-forwarding,permitopen="127.0.0.1:19097",command="/usr/sbin/nologin"`；再在 sshd 里用 `Match User` 把 `AllowTcpForwarding` 设为 `local`、`AllowStreamLocalForwarding` 设为 `no`。`sshd -t` 检查后再重载 SSH。

## 网站源站

### 第一个测速点（SSH 隧道）

1. 备份 `subhub.service` 的 drop-in、现有测速配置和数据库。本机的 `subhub-mihomo` 保留，供回退。
2. 创建 `/etc/babel-shanghai`（`root:subhub`，`750`），放入 `subhub` 所有的专用密钥 `id_ed25519`（`600`）和已核对指纹的 `known_hosts`。创建 `tunnel.env`，写入 `SHANGHAI_SSH_DESTINATION=babel-ssh-forward@checker.example.com`。
3. 安装 `babel-shanghai-tunnel.service`，重载 systemd 并启动。带鉴权请求 `http://127.0.0.1:19097/version` 确认能连上，再 `enable`。
4. 把 `50-shanghai-checker.conf` 装到 `/etc/systemd/system/subhub.service.d/`，`daemon-reload` 后重启 `subhub`。在面板点「立即检测」，确认测速在远端发起，订阅能正常拉取。
5. 可选：`restore.py` 和 `babel-shanghai-restore.{service,timer}`（`restore.py` 装到 `/etc/babel-shanghai/`，`root:root`，`644`）。网站在测速前已经会给刚重启的测速内核重新下发配置；这个定时器每 45 秒检查一次，只是让远端重启后不必等到下一轮测速才恢复。

### 第二个测速点（Tailscale）

1. 在源站确认能连上：`tailscale ping <测速 VPS 的 tailnet 地址>`，再带鉴权请求 `http://<tailnet 地址>:19097/version`。
2. 把 `60-second-checker.conf` 装到 `/etc/systemd/system/subhub.service.d/`，改成实际的 tailnet 地址和两个测速点的名称（显示在节点页表头和事件日志里），`daemon-reload` 后重启 `subhub`（发布新版本时也会重启）。
3. 下一轮测速后，节点页会多出一列。

## 回退

- 去掉第二个测速点：删除 `subhub.service.d/60-second-checker.conf`，`daemon-reload` 并重启 `subhub`。测速 VPS 上 `systemctl disable --now babel-speedcheck`。
- 去掉第一个测速点：删除 `subhub.service.d/50-shanghai-checker.conf`，`daemon-reload` 并重启 `subhub`，测速回到源站本机的 `subhub-mihomo`。确认面板、节点状态和订阅都正常后，停用 `babel-shanghai-restore.timer` 和 `babel-shanghai-tunnel.service`。
