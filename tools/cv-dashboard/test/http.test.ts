import { ServerResponse, IncomingMessage } from "node:http";
import { Socket } from "node:net";
import { describe, expect, it } from "vitest";
import { inlineName } from "../server/http";

describe("inlineName", () => {
  it("a Chinese file name gives a valid header and keeps the name", () => {
    const v = inlineName('CV_王"小明 (1).pdf');
    const res = new ServerResponse(new IncomingMessage(new Socket()));
    expect(() => res.writeHead(200, { "content-disposition": v })).not.toThrow();
    expect(v).toContain('filename="CV_____ (1).pdf"');
    expect(decodeURIComponent(v.split("filename*=UTF-8''")[1])).toBe('CV_王"小明 (1).pdf');
  });
});
