import axios from "axios";
import { createRequestDeviceProof } from "./deviceIdentity";

const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL ||
  "https://api.electronicspos.shop/api";

const api = axios.create({
  baseURL: API_BASE_URL,
  headers: {
    "Content-Type": "application/json",
  },
});

const isPublicRoute = () => {
  const path = window.location.hash.startsWith("#/")
    ? window.location.hash.slice(1).split("?")[0]
    : window.location.pathname;
  return [
    "/",
    "/about",
    "/services",
    "/contact",
    "/login",
    "/forgot-password",
    "/reset-password",
    "/verify-email",
  ].includes(path);
};

api.interceptors.request.use(async (config) => {
  if (config.skipAuth) return config;

  const token = localStorage.getItem("access_token");

  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }

  if (token && !config.skipDeviceProof) {
    const requestUrl = new URL(
      `${(config.baseURL || API_BASE_URL).replace(/\/+$/, "")}/${(config.url || "").replace(/^\/+/, "")}`,
      window.location.origin
    );
    const proof = await createRequestDeviceProof(
      config.method || "GET",
      requestUrl.pathname
    );
    config.headers["X-Device-Timestamp"] = proof.timestamp;
    config.headers["X-Device-Nonce"] = proof.nonce;
    config.headers["X-Device-Proof"] = proof.signature;
  }

  return config;
});

api.interceptors.response.use(
  (response) => response,
  async (error) => {
    const originalRequest = error.config;

    if (
      error.response?.status === 401 &&
      !originalRequest.skipAuth &&
      !originalRequest._retry &&
      localStorage.getItem("refresh_token")
    ) {
      originalRequest._retry = true;

      try {
        const requestUrl = new URL("/api/auth/refresh/", window.location.origin);
        const proof = await createRequestDeviceProof(
          "POST",
          requestUrl.pathname
        );
        const response = await axios.post(
          `${API_BASE_URL}/auth/refresh/`,
          {
            refresh: localStorage.getItem("refresh_token"),
          },
          {
            headers: {
              "X-Device-Timestamp": proof.timestamp,
              "X-Device-Nonce": proof.nonce,
              "X-Device-Proof": proof.signature,
            },
          }
        );

        localStorage.setItem("access_token", response.data.access);
        if (response.data.refresh) {
          localStorage.setItem("refresh_token", response.data.refresh);
        }
        originalRequest.headers.Authorization =
          `Bearer ${response.data.access}`;

        return api(originalRequest);
      } catch {
        localStorage.removeItem("access_token");
        localStorage.removeItem("refresh_token");
        if (!isPublicRoute()) {
          window.location.href = "/login";
        }
      }
    }

    return Promise.reject(error);
  }
);

export default api;