export async function api(path, body, provider) {
  let r;
  try {
    r = await fetch("/api/" + path, {
      headers: {
        "Content-Type": "application/json",
        Accept: "application/json",
        ...(provider
          ? {
              "X-EG-Provider": provider.id,
              "X-EG-Model": provider.model,
              "X-EG-Key": provider.key,
            }
          : {}),
        Authorization: "Bearer " + (sessionStorage.egKey || ""),
      },
      redirect: "error",
      method: body ? "POST" : "GET",
      body: body ? JSON.stringify(body) : undefined,
    });
  } catch {
    throw new Error(
      "Couldn’t reach ExecutionGuard. Check your connection and reopen the app if your session expired.",
    );
  }
  return readResponse(r, path);
}

export async function readResponse(response, path) {
  const { status } = response;
  const type = response.headers
    .get("content-type")
    ?.split(";")[0]
    .trim()
    .toLowerCase();
  const invalid = () =>
    new Error(
      `ExecutionGuard couldn't read the API response (HTTP ${status}). ` +
        (status >= 500
          ? "The service may be unavailable. Try again shortly."
          : "Reopen the app and check that your session is active."),
    );
  // A sign-in page or gateway can replace the API response, even on HTTP 200.
  if (type !== "application/json" && !type?.endsWith("+json")) throw invalid();
  let data;
  try {
    data = await response.json();
  } catch {
    throw invalid();
  }
  if (!data || typeof data !== "object") throw invalid();
  if (!response.ok) {
    const detail = Array.isArray(data.detail)
      ? data.detail
          .map((e) => e?.msg)
          .filter(Boolean)
          .join(" · ")
      : data.detail;
    if (!detail || typeof detail !== "string") throw invalid();
    const error = new Error(detail);
    error.needsToken = status === 401 && path === "config";
    throw error;
  }
  if (
    path === "provider/models" &&
    (!Array.isArray(data.models) ||
      !data.models.length ||
      data.models.some((id) => typeof id !== "string" || !id.trim()))
  )
    throw invalid();
  if (path === "provider/check" && data.ok !== true) throw invalid();
  if (path === "config" && !data.examples?.length) throw invalid();
  return data;
}
