import assert from "node:assert/strict";
import { describe, it } from "node:test";

import {
  decodeWorkbenchEvent,
  SSEFrameParser,
  streamPostSSE,
} from "../sse.ts";
import type { WorkbenchSSEEvent } from "../../types/api.ts";

describe("SSEFrameParser", () => {
  it("parses chunked frames, CRLF delimiters, and ignores comments", () => {
    const parser = new SSEFrameParser();
    const part1 = ": keep-alive\r\n\r\nevent: node\r\ndata: {\"no";
    const part2 =
      "de\":\"Planner\"}\r\n\r\nevent: token\ndata: {\"content\":\"中文\"}\n\n";

    assert.deepEqual(parser.push(part1), []);
    const frames = parser.push(part2);
    assert.deepEqual(frames, [
      { event: "node", data: '{"node":"Planner"}' },
      { event: "token", data: '{"content":"中文"}' },
    ]);
    assert.deepEqual(parser.flush(), []);
  });

  it("decodes known workbench events and rejects unknown event names", () => {
    const decoded = decodeWorkbenchEvent({
      event: "plan",
      data: JSON.stringify({
        tasks: [
          {
            id: "lit",
            kind: "lit",
            goal: "查询试验",
            tools: ["search_evidence"],
          },
        ],
        ae_query: null,
        recalled_template: null,
      }),
    });
    assert.equal(decoded.event, "plan");
    assert.equal(decoded.data.tasks.length, 1);

    assert.throws(
      () =>
        decodeWorkbenchEvent({
          event: "unknown_kind",
          data: "{}",
        }),
      /未知 SSE 事件类型/,
    );
  });
});

describe("streamPostSSE", () => {
  it("streams UTF-8 chunks across boundaries and resolves on terminal event", async () => {
    const originalFetch = globalThis.fetch;
    const encoder = new TextEncoder();
    const payload =
      'event: node\ndata: {"node":"Planner"}\n\n' +
      'event: token\ndata: {"content":"临床证据对比"}\n\n' +
      'event: done\ndata: {"thread_id":"t-1","final_response":"临床证据对比"}\n\n';
    const bytes = encoder.encode(payload);

    // Deliberately split inside a multi-byte Chinese UTF-8 character.
    const splitIndex = payload.indexOf("临床") + 1;
    const stream = new ReadableStream<Uint8Array>({
      start(controller) {
        controller.enqueue(bytes.slice(0, splitIndex));
        controller.enqueue(bytes.slice(splitIndex));
        controller.close();
      },
    });

    globalThis.fetch = async () =>
      new Response(stream, {
        status: 200,
        headers: { "Content-Type": "text/event-stream" },
      });

    try {
      const received: WorkbenchSSEEvent[] = [];
      const terminal = await streamPostSSE(
        "/api/threads/t-1/runs",
        { message: "测试" },
        (ev) => received.push(ev),
        new AbortController().signal,
      );
      assert.equal(terminal, "done");
      assert.deepEqual(
        received.map((item) => item.event),
        ["node", "token", "done"],
      );
      assert.equal(
        received[1].event === "token" ? received[1].data.content : "",
        "临床证据对比",
      );
    } finally {
      globalThis.fetch = originalFetch;
    }
  });

  it("throws when the stream closes without a terminal event", async () => {
    const originalFetch = globalThis.fetch;
    const encoder = new TextEncoder();
    const stream = new ReadableStream<Uint8Array>({
      start(controller) {
        controller.enqueue(
          encoder.encode('event: node\ndata: {"node":"Planner"}\n\n'),
        );
        controller.close();
      },
    });

    globalThis.fetch = async () =>
      new Response(stream, {
        status: 200,
        headers: { "Content-Type": "text/event-stream" },
      });

    try {
      await assert.rejects(
        () =>
          streamPostSSE(
            "/api/threads/t-1/runs",
            { message: "中断" },
            () => {},
            new AbortController().signal,
          ),
        /结束事件前已关闭/,
      );
    } finally {
      globalThis.fetch = originalFetch;
    }
  });
});
