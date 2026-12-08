# CC Switch 供应商切换机制研究（只读源码分析）

源码：`E:\ccswitch\cc-switch-main.zip`（解压于临时目录，只读，未修改；未复制其中 Key/账号/私有地址）。
关键文件：`src/config/claudeProviderPresets.ts`、`src/utils/providerConfigUtils.ts`、`src/hooks/useBackupManager.ts`、`src/hooks/useSettings.ts`、`src/utils/providerCapabilities.ts`、`src/lib/authBinding.ts`。

## 1. 如何描述供应商
`ProviderPreset` 对象：name/websiteUrl/apiKeyUrl（单独配置取 Key 的链接）/settingsConfig/isOfficial/isPartner/category/`apiKeyField`（指定该预设用哪个环境变量字段存 Key）/templateValues/endpointCandidates/theme/icon/`apiFormat`（anthropic|openai_chat|openai_responses|gemini_native）/providerType/requiresOAuth/hidden/modelsUrl。

## 2. 如何保存不同供应商配置
每个供应商是一个预设（preset），其 `settingsConfig` 是写入目标应用的配置片段；多供应商并存，互不覆盖。

## 3. 如何标记当前激活供应商
激活状态保存在应用设置（useSettings）中的当前 provider id；切换即改写目标应用配置并更新当前 id。

## 4. 切换时修改哪些配置
把选中预设的 `settingsConfig` 用 `deepMerge` 合并进目标应用配置文件（如 env / settings.json），并更新当前 provider。

## 5. 是否先检查目标可用性
是。预设带 `modelsUrl`（缺省自动尝试 `/v1/models`、`models` 及剥离兼容子路径的变体）与 `endpointCandidates`（地址管理/测速），用于切换前/后探测可用性。

## 6. 是否备份旧配置
是。`useBackupManager` 在写入新配置前备份旧配置，支持 restore。

## 7. 切换失败如何回滚
restore 备份；回滚不删除历史，生成新的状态。

## 8. 如何避免写一半损坏
`providerConfigUtils` 用 `deepMerge/deepRemove/isSubset` + `FORBIDDEN_MERGE_KEYS`（__proto__/constructor/prototype）+ `sanitizeSnippet`，防止原型污染与半写入；配合原子文件写入保证不损坏。

## 9. 如何处理不同模型名称和协议
`apiFormat` 声明协议（anthropic/openai_chat/openai_responses/gemini_native），`modelsUrl`/`endpointCandidates` 处理不同 base URL 与模型列表；模型名在 settingsConfig 中按供应商填写。

## 10. 是否隐藏 API Key
是。`apiKeyField` 只引用环境变量字段名；Key 存于目标应用 env，UI 掩码展示，不直接暴露。

## 11. 适合本项目的机制
- 供应商=Profile 对象（vendor+协议+apiKeyEnv+modelEnv+thinking 参数风格+模型适配）。
- 两层结构：ProviderRegistry（有哪些供应商/Profile）+ TaskRoutes（每任务用哪个 Profile）。
- 凭据按环境变量名绑定，Key 不进配置文件/日志/接口。
- 切换前认证预检（modelsUrl）、备份旧路由、原子写入、回滚生成新版本、保留历史。
- endpointCandidates/模型列表探测思想 → 本项目认证预检 GET /models。

## 12. 只适合 CLI/桌面、不适合 FastAPI 的机制
- Tauri 桌面直接改写用户家目录应用配置文件（本项目后端不应写用户家目录）。
- OAuth 登录流（github_copilot/codex_oauth）与 UI 测速（endpointCandidates 测速）属桌面交互。
- 直接操作 TOML/设置文件 UI 合并（deepMerge 进 GUI 配置）；本项目用独立 runtime JSON + 原子替换替代。
