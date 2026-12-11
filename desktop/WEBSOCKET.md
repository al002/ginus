# Python WebSocket 客户端

`src/api/websocket.ts` 导出共享的 `backendSocket`。应用启动时连接 Tauri 注入的 `window.__GINUS_WS__`（独立运行 Vite 时默认连接 `ws://127.0.0.1:8765/v1/ws`），收到协议版本为 1 的 `ready` 后进入 `connected` 状态。组件可通过 `onStateChange` 和 `onEvent` 订阅状态与服务端事件；两者均返回取消订阅函数。

每次握手都通过子协议发送 `ginus.v1` 和 `auth.<token>`，服务端验证 token、Host 和 Origin 后只选择 `ginus.v1`。客户端检查选择的子协议。token 缺失或包含不允许的字符时连接状态为 `configuration-error`；修正配置后可再次调用 `start()`。认证握手头不得记录在日志中。

```ts
import { backendSocket } from './api/websocket'

const unsubscribe = backendSocket.onEvent((event) => {
  if (event.type === 'session.snapshot') console.log(event)
})

const reply = await backendSocket.request<{ message_id: string; text: string }>(
  'debug.send',
  { message_id: crypto.randomUUID(), text: '你好' },
)
unsubscribe()
```

请求自动生成 `request_id` 并匹配 ack/error；服务端错误抛出 `WebSocketCommandError`。连接中断或请求超时会拒绝 Promise，调用方需处理错误。请求不会自动重发：服务端可能已经处理成功，业务层应按其幂等规则决定是否重试。

客户端每 20 秒发送一次 `ping`，10 秒内未收到对应 pong 时断开并以 1–10 秒带抖动退避重连。每次重新连接都会触发 `ready` 事件，业务层可据此重新订阅和同步状态。`stop()` 清理定时器和连接，并拒绝未完成的请求。

运行客户端行为测试：`node --test desktop/tests/websocket.test.mjs`（需要支持直接运行 TypeScript 的 Node.js）。

## HTTP

`src/api/http.ts` 导出共享的 `httpApi`，提供 `get`、`post`、`put`、`patch`、`delete` 和 `request`。它从 `window.__GINUS_HTTP__` 与 `window.__GINUS_API_TOKEN__` 读取地址和 token，自动添加 Bearer 认证；JSON 方法自动序列化请求体。非 2xx 响应抛出包含 `status` 和响应 `detail` 的 `HttpApiError`，网络错误由 fetch 抛出。

```ts
import { httpApi } from './api/http'

const health = await httpApi.get<{ ready: boolean }>('/v1/health')
const provider = await httpApi.post('/v1/providers', { name: 'example' })
```

Tauri 正常启动时生成 token 并同时传给 Python 与页面。使用 `--no-backend` 连接独立 Python 服务时，在启动 Tauri 前设置相同的 `GINUS_API_TOKEN` 环境变量；token 只能包含 HTTP token 字符，建议使用随机十六进制字符串。独立运行 Vite 时没有 Tauri 注入，默认地址仍可用于公开的 health 接口，受保护接口需要显式提供 token。
