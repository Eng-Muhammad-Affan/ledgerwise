import axios from "axios";

export const API = `${process.env.REACT_APP_BACKEND_URL}/api`;
export const api = axios.create({ baseURL: API, withCredentials: true });

export const errMsg = (e, fallback = "Something went wrong") =>
  e?.response?.data?.error?.message || e?.message || fallback;

export const fmtMoney = (v) =>
  v === null || v === undefined ? "—" : `PKR ${Number(v).toLocaleString("en-PK", { maximumFractionDigits: 0 })}`;

export const fmtTime = (iso) =>
  iso ? new Date(iso).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit", timeZone: "Asia/Karachi" }) : "—";

export const fmtDateTime = (iso) =>
  iso ? new Date(iso).toLocaleString("en-GB", { dateStyle: "medium", timeStyle: "short", timeZone: "Asia/Karachi" }) : "—";

export const pct = (v) => (v === null || v === undefined ? "—" : `${v}%`);

export const todayISO = () => new Date().toLocaleDateString("en-CA", { timeZone: "Asia/Karachi" });

export const monthStartISO = () => todayISO().slice(0, 8) + "01";

export async function download(path, filename, params) {
  const res = await api.get(path, { responseType: "blob", params });
  const url = URL.createObjectURL(res.data);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}
