import axios from "axios";

const PRODUCTION_API_URL = "https://ai-agent-1-tbby.onrender.com";
const configuredApiUrl = (import.meta.env.VITE_API_URL || "").trim();
const isLocalConfiguredUrl = /^https?:\/\/(localhost|127\.0\.0\.1)(:\d+)?(\/|$)/i.test(configuredApiUrl);
const isLocalBrowserHost =
  typeof window !== "undefined" &&
  /^(localhost|127\.0\.0\.1)$/i.test(window.location.hostname);
const effectiveConfiguredUrl =
  import.meta.env.PROD && isLocalConfiguredUrl && !isLocalBrowserHost ? "" : configuredApiUrl;
const fallbackApiUrl = import.meta.env.DEV ? "http://localhost:8000" : PRODUCTION_API_URL;

export const API_BASE_URL = (effectiveConfiguredUrl || fallbackApiUrl).replace(/\/+$/, "");

const api = axios.create({
  baseURL: API_BASE_URL,
  timeout: 65000,
  headers: {
    "Content-Type": "application/json",
  },
});

/**
 * Formats Axios and HTTP errors into user-facing messages.
 */
export function formatApiError(error) {
  if (error?.code === "ECONNABORTED" || error?.message?.toLowerCase().includes("timeout")) {
    return `Request timed out reaching ${API_BASE_URL}. If the Render backend is waking from sleep, please try again.`;
  }

  const detail = error?.response?.data?.detail;
  if (typeof detail === "string" && detail.trim()) {
    return detail;
  }
  if (Array.isArray(detail) && detail.length > 0) {
    return detail.map((item) => item?.msg || JSON.stringify(item)).join("; ");
  }

  if (error?.response) {
    return `Backend returned HTTP ${error.response.status}.`;
  }

  return `Unable to reach the backend at ${API_BASE_URL}. Check that the server is running and CORS allows this origin.`;
}

export default api;
