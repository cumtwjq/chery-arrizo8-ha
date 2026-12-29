# 安装与升级

1. 备份 HA 中的 `/config/custom_components/chery_arrizo8`，以及你自行填写过高德 Key 的 `/config/www/arrizo8/arrizo8-overview-card.js`。
2. 解压 `chery_arrizo8-1.1.0.zip`，将整个 `custom_components/chery_arrizo8` 上传到 HA 的 `/config/custom_components/`，覆盖同名目录。此次新增 `app_protocol.py` 和 `app_protocol.json`，必须一起上传。将 `www/arrizo8` 上传到 `/config/www/`；若曾把高德 Key 填在 JS 中，先备份那两行再覆盖。然后重启 HA。
3. 重启 HA。新用户在“设置 → 设备与服务 → 添加集成”搜索“奇瑞艾瑞泽8”，输入已获车辆授权的手机号和密码，然后选择车辆。
4. 旧版用户打开原集成的“配置”并重新登录，只填写手机号和密码。原实体尽量保持原有唯一 ID；请核对仪表板和自动化引用。登录同一账号可能让手机 App 退出。
5. 确认车况正常、上报时间有值后，再测试车锁与寻车。其他控制标有“实验”，请只在车旁确认安全时操作。

配置流程在创建条目前会向奇瑞云端读取一次车况作验证。密码不写入 HA 配置；手机号、App 刷新凭证和车辆访问令牌会保存在 HA 配置中。请保护 HA 备份和诊断下载。临时网络故障或奇瑞接口限流时稍后再试。

新登录条目使用加密登录和加密续期；老条目在成功重新登录前继续使用原续期格式。运行时仅连接奇瑞官方服务。若仍失败，HA 日志会记录失败阶段及 HTTP 状态码，不记录密码、令牌或响应正文。

卡片安装见 [CARD.md](CARD.md)。
