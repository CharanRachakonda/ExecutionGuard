import { test } from "node:test";
import assert from "node:assert/strict";
import { readResponse } from "../src/api.js";

test("reject HTML and empty or malformed JSON without exposing the body", async () => {
  for (const [status, type, body] of [
    [200, "text/html", "<!DOCTYPE html>private page"],
    [502, "text/html", "<!DOCTYPE html>gateway"],
    [401, "text/html", "<html>Login</html>"],
    [200, "application/json", "<!DOCTYPE html>wrong header"],
    [200, "application/json", "{"],
    [503, "text/plain", ""],
  ]) {
    const res = new Response(body, {
      status,
      headers: { "content-type": type },
    });
    await assert.rejects(readResponse(res, "config"), (e) => {
      assert.match(e.message, new RegExp("HTTP " + status));
      assert.doesNotMatch(
        e.message,
        /Unexpected token|DOCTYPE|private page|<html>/,
      );
      assert.ok(!e.needsToken);
      return true;
    });
  }
});

test("show workspace login only for an authenticated API challenge", async () => {
  await assert.rejects(
    readResponse(
      Response.json({ detail: "Enter token" }, { status: 401 }),
      "config",
    ),
    { needsToken: true },
  );
  await assert.rejects(
    readResponse(
      Response.json({ detail: "Groq rejected key" }, { status: 422 }),
      "provider/check",
    ),
    { message: "Groq rejected key", needsToken: false },
  );
  await assert.rejects(
    readResponse(
      Response.json({ detail: [{ msg: "Malformed input" }] }, { status: 422 }),
      "reviews",
    ),
    /Malformed input/,
  );
});

test("only a confirmed connection can enable live reviews", async () => {
  for (const bad of [{}, null, { ok: false }, { ok: "true" }]) {
    await assert.rejects(
      readResponse(Response.json(bad), "provider/check"),
      /API response/,
    );
  }
  assert.deepEqual(
    await readResponse(Response.json({ ok: true }), "provider/check"),
    { ok: true },
  );
  assert.deepEqual(await readResponse(Response.json([]), "reviews"), []);
});

test("only display a nonempty list of Groq model IDs", async () => {
  for (const bad of [
    {},
    { models: [] },
    { models: [null] },
    { models: [""] },
  ]) {
    await assert.rejects(readResponse(Response.json(bad), "provider/models"));
  }
  const response = { models: ["openai/gpt-oss-120b"] };
  assert.deepEqual(
    await readResponse(Response.json(response), "provider/models"),
    response,
  );
});
