import { useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";

const API_BASE_URL = "http://127.0.0.1:8765";
const WS_URL = "ws://127.0.0.1:8765/v1/ws";

type ServerFrame =
  | { type: "ready"; protocol_version: number; server_id: string }
  | {
      type: "ack"; request_id: string; command: "debug.send";
      payload: { message_id: string; text: string };
    }
  | { type: "error"; request_id: string | null; error: { message: string } };

export default function App() {
  const socket = useRef<WebSocket | null>(null);
  const pending = useRef<string | null>(null);
  const [connected, setConnected] = useState(false);
  const [status, setStatus] = useState("正在连接 Python server…");
  const [text, setText] = useState("你好 Ginus");
  const [sending, setSending] = useState(false);
  const [result, setResult] = useState("");

  useEffect(() => {
    let active = true;
    let ws: WebSocket | null = null;
    let timeout: ReturnType<typeof setTimeout> | undefined;
    async function connect() {
      try {
        const response = await fetch(`${API_BASE_URL}/v1/health`, {
          signal: AbortSignal.timeout(5000),
        });
        if (!response.ok) throw new Error(`health HTTP ${response.status}`);
        const health = await response.json();
        if (!health.ready || health.protocol_version !== 1) {
          throw new Error("后端未就绪或协议版本不兼容");
        }
        if (!active) return;
        ws = new WebSocket(WS_URL);
        socket.current = ws;
        timeout = setTimeout(() => ws?.close(1000, "ready timeout"), 10000);
        ws.onmessage = (event) => {
          if (!active) return;
          try {
            const frame = JSON.parse(event.data) as ServerFrame;
            if (frame.type === "ready") {
              if (frame.protocol_version !== 1) {
                throw new Error("WebSocket 协议版本不兼容");
              }
              clearTimeout(timeout);
              setConnected(true);
              setStatus("后端就绪，WebSocket 已连接");
            } else if (frame.request_id === pending.current) {
              pending.current = null;
              setSending(false);
              setResult(frame.type === "ack"
                ? `${frame.payload.text}\nmessage_id=${frame.payload.message_id}`
                : `发送失败 ${frame.error.message}`);
            }
          } catch (error) {
            setResult(`协议错误 ${String(error)}`);
            ws?.close(1000, "invalid frame");
          }
        };
        ws.onerror = () => {
          if (active) setStatus("WebSocket 连接错误，请检查后端终端");
        };
        ws.onclose = (event) => {
          clearTimeout(timeout);
          if (!active) return;
          setConnected(false);
          setSending(false);
          setStatus(`连接已关闭，code=${event.code}，刷新窗口可重连`);
          if (pending.current) {
            setResult("连接中断，尚未收到发送确认，请核对终端消息");
            pending.current = null;
          }
        };
      } catch (error) {
        if (active) setStatus(`启动失败 ${String(error)}`);
      }
    }
    void connect();
    return () => {
      active = false;
      clearTimeout(timeout);
      socket.current = null;
      ws?.close();
    };
  }, []);

  function sendMessage(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const message = text.trim();
    const ws = socket.current;
    if (!connected || !ws || ws.readyState !== WebSocket.OPEN || pending.current || !message) return;
    const requestId = crypto.randomUUID();
    pending.current = requestId;
    setSending(true);
    setResult("发送中…");
    ws.send(JSON.stringify({
      type: "debug.send", request_id: requestId,
      payload: { message_id: crypto.randomUUID(), text: message },
    }));
  }

  return (
    <main>
      <h1>Ginus</h1>
      <p role="status">{status}</p>
      <form onSubmit={sendMessage}>
        <label htmlFor="message">消息</label>
        <input
          id="message"
          required
          maxLength={4000}
          value={text}
          onChange={(event) => setText(event.target.value)}
        />
        <button type="submit" disabled={!connected || sending || !text.trim()}>
          {sending ? "发送中…" : "发送"}
        </button>
      </form>
      <pre aria-live="polite">{result}</pre>
    </main>
  );
}
