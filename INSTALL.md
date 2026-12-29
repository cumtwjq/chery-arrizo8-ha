# 安装与升级

1. 备份 HA 中的 `/config/custom_components/chery_arrizo8`，以及你自行填写过高德 Key 的 `/config/www/arrizo8/arrizo8-overview-card.js`。
2. 解压 `chery_arrizo8-1.0.4.zip`，将 `custom_components/chery_arrizo8` 上传到 HA 的 `/config/custom_components/`，覆盖同名目录。若旧版留下不属于新版的 Python 文件，请删除旧目录后再上传新版。将 `www/arrizo8` 上传到 `/config/www/`。从 1.0.3 升级至少覆盖 `account_login.py`、`config_flow.py`、`manifest.json`、`strings.json` 与 `translations/zh-Hans.json`，然后重启 HA。若高德 Key 填在 JS 文件开头，覆盖前先备份；推荐将 Key 与安全密钥填在卡片 YAML 中。
3. 重启 HA。新用户在“设置 → 设备与服务 → 添加集成”搜索“奇瑞艾瑞泽8”，输入已获车辆授权的手机号和密码，然后选择车辆。
4. 旧版用户打开原集成的“配置”并重新登录。若有自己合法持有的 App 登录通道密钥，可将其 Base64 值填入新增字段，启用加密登录；留空仍使用旧方式。该密钥只在本次提交时使用，不保存。原实体尽量保持原有唯一 ID；请核对仪表板和自动化引用。登录同一账号可能让手机 App 退出。
5. 确认车况正常、上报时间有值后，再测试车锁与寻车。其他控制标有“实验”，请只在车旁确认安全时操作。

配置流程在创建条目前会向奇瑞云端读取一次车况作验证。密码不写入 HA 配置，App 刷新凭证和车辆访问令牌保存在 HA 配置中；请保护 HA 备份和诊断下载。临时网络故障或奇瑞接口限流时稍后再试。

1.0.4 的加密登录只改变取得初始 App 凭证的请求形式，现有凭证续期流程保持原样。未提供通道密钥时，升级本身不会修复旧登录接口被拒绝的问题；集成不访问哈基瑞的密钥服务。

卡片安装见 [CARD.md](CARD.md)。
