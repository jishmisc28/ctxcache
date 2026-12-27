// An ordinary TypeScript application. It knows nothing about ctxcache.
// usage: node --experimental-strip-types app.ts API SHAPE [stream]
import Anthropic from "@anthropic-ai/sdk";
import { GoogleGenAI } from "@google/genai";
import OpenAI from "openai";

const [api, shape, mode] = process.argv.slice(2);
const stream: boolean = mode === "stream";
const POLICY: string = "Follow the written refund policy for every request. ".repeat(600);

function system(): string {
  return shape === "clock" ? `Current time: ${new Date().toISOString()}\n${POLICY}` : POLICY;
}

async function ask(i: number): Promise<string> {
  const question = `Question ${i}`;
  if (api === "anthropic") {
    const request = {
      model: "claude-sonnet-5-6",
      max_tokens: 64,
      system: [{ type: "text" as const, text: system(), cache_control: { type: "ephemeral" as const } }],
      messages: [{ role: "user" as const, content: question }],
    };
    const client = new Anthropic();
    const reply = stream
      ? await client.messages.stream(request).finalMessage()
      : await client.messages.create(request);
    const block = reply.content[0];
    return block.type === "text" ? block.text : "";
  }
  if (api === "gemini") {
    const client = new GoogleGenAI({ apiKey: process.env.GEMINI_API_KEY });
    const reply = await client.models.generateContent({
      model: "gemini-2.5-flash",
      contents: question,
      config: { systemInstruction: system() },
    });
    return reply.text ?? "";
  }
  const client = new OpenAI();
  if (stream) {
    let text = "";
    const events = await client.responses.create({
      model: "gpt-5.5", instructions: system(), input: question, stream: true,
    });
    for await (const event of events) {
      if (event.type === "response.output_text.delta") text += event.delta;
    }
    return text;
  }
  const reply = await client.chat.completions.create({
    model: "gpt-5.5",
    messages: [{ role: "system", content: system() }, { role: "user", content: question }],
  });
  return reply.choices[0].message.content ?? "";
}

for (let i = 0; i < 3; i++) {
  const text = await ask(i);
  if (!text.startsWith("SIMULATED")) throw new Error(`unexpected reply: ${text}`);
}
