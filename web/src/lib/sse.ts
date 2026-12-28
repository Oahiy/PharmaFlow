import type {
  CriticEventData,
  DoneEventData,
  ErrorEventData,
  InterruptEventData,
  NodeEventData,
  PlanEventData,
  TokenEventData,
  ToolCallEventData,
  ToolResultEventData,
  WorkbenchSSEEvent,
} from "../types/api.ts";
import { parseApiError } from "./api.ts";

export interface RawSSEFrame {
  event: string;
  data: string;
}

/**
 * Incremental Server-Sent Events parser supporting arbitrarily chunked UTF-8 streams,
 * CRLF or LF delimiters, comment lines, and multi-line data fields.
 */
export class SSEFrameParser {
  private buffer = "";

  push(chunk: string): RawSSEFrame[] {
    this.buffer += chunk.replace(/\r\n/g, "\n");
    const frames: RawSSEFrame[] = [];

    let boundary = this.buffer.indexOf("\n\n");
    while (boundary !== -1) {
      const rawBlock = this.buffer.slice(0, boundary);
      this.buffer = this.buffer.slice(boundary + 2);
      const parsed = this.parseBlock(rawBlock);
      if (parsed !== null) {
        frames.push(parsed);
      }
      boundary = this.buffer.indexOf("\n\n");
    }
    return frames;
  }

  flush(): RawSSEFrame[] {
    if (!this.buffer.trim()) {
      this.buffer = "";
      return [];
    }
    const parsed = this.parseBlock(this.buffer);
    this.buffer = "";
    return parsed === null ? [] : [parsed];
  }

  private parseBlock(block: string): RawSSEFrame | null {
    let eventName = "message";
    const dataLines: string[] = [];

    for (const line of block.split("\n")) {
      if (!line || line.startsWith(":")) {
        continue;
      }
      const colon = line.indexOf(":");
      const field = colon === -1 ? line : line.slice(0, colon);
      const rawValue = colon === -1 ? "" : line.slice(colon + 1);
      const value = rawValue.startsWith(" ") ? rawValue.slice(1) : rawValue;

      if (field === "event") {
        eventName = value;
      } else if (field === "data") {
        dataLines.push(value);
      }
    }

    if (dataLines.length === 0) {
      return null;
    }
    return { event: eventName, data: dataLines.join("\n") };
  }
}

export function decodeWorkbenchEvent(frame: RawSSEFrame): WorkbenchSSEEvent {
  const payload = JSON.parse(frame.data) as unknown;
  switch (frame.event) {
    case "node":
      return { event: "node", data: payload as NodeEventData };
    case "plan":
      return { event: "plan", data: payload as PlanEventData };
    case "critic":
      return { event: "critic", data: payload as CriticEventData };
    case "tool_call":
      return { event: "tool_call", data: payload as ToolCallEventData };
    case "tool_result":
      return { event: "tool_result", data: payload as ToolResultEventData };
    case "token":
      return { event: "token", data: payload as TokenEventData };
    case "interrupt":
      return { event: "interrupt", data: payload as InterruptEventData };
    case "done":
      return { event: "done", data: payload as DoneEventData };
    case "error":
      return { event: "error", data: payload as ErrorEventData };
    default:
      throw new Error(`未知 SSE 事件类型：${frame.event}`);
  }
}

export async function streamPostSSE(
  url: string,
  body: unknown,
  onEvent: (event: WorkbenchSSEEvent) => void,
  signal: AbortSignal,
): Promise<"done" | "interrupt" | "error"> {
  const response = await fetch(url, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Accept: "text/event-stream",
    },
    body: JSON.stringify(body),
    signal,
  });

  if (!response.ok) {
    throw await parseApiError(response);
  }
  if (response.body === null) {
    throw new Error("服务端未返回可读的 SSE 响应流。");
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder("utf-8");
  const parser = new SSEFrameParser();
  let terminal: "done" | "interrupt" | "error" | null = null;

  try {
    while (true) {
      const { value, done } = await reader.read();
      if (done) {
        break;
      }
      const text = decoder.decode(value, { stream: true });
      for (const frame of parser.push(text)) {
        const event = decodeWorkbenchEvent(frame);
        onEvent(event);
        if (
          event.event === "done" ||
          event.event === "interrupt" ||
          event.event === "error"
        ) {
          terminal = event.event;
        }
      }
    }

    const tail = decoder.decode();
    for (const frame of [...parser.push(tail), ...parser.flush()]) {
      const event = decodeWorkbenchEvent(frame);
      onEvent(event);
      if (
        event.event === "done" ||
        event.event === "interrupt" ||
        event.event === "error"
      ) {
        terminal = event.event;
      }
    }
  } finally {
    reader.releaseLock();
  }

  if (terminal === null) {
    throw new Error("SSE 连接在收到结束事件前已关闭。");
  }
  return terminal;
}
