export const API_URL =
  import.meta.env.VITE_API_URL ||
  (import.meta.env.PROD ? "" : "http://localhost:8000");

export async function api<T>(path: string, options: RequestInit = {}): Promise<T> {
  const token = localStorage.getItem("pos_token");
  const response = await fetch(`${API_URL}${path}`, {
    ...options,
    headers: {
      "Content-Type": "application/json",
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...options.headers,
    },
  });

  if (response.status === 401) {
    localStorage.removeItem("pos_token");
    localStorage.removeItem("pos_user");
    window.location.href = "/login";
    throw new Error("Session expired");
  }

  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
  
    const detail = Array.isArray(data.detail)
      ? data.detail
          .map((d: { loc?: (string | number)[]; msg?: string }) => {
            const field = d.loc ? d.loc[d.loc.length - 1] : "";
            return field ? `${field}: ${d.msg}` : d.msg;
          })
          .join(" | ")
      : data.detail;
    throw new Error(detail || "ເກີດຂໍ້ຜິດພາດໃນການເຊື່ອມຕໍ່");

  }
  return data as T;
}

export async function downloadFile(path: string, filename: string): Promise<void> {
  const token = localStorage.getItem("pos_token");
  const response = await fetch(`${API_URL}${path}`, {
    headers: token ? { Authorization: `Bearer ${token}` } : {},
  });
  if (response.status === 401) {
    localStorage.removeItem("pos_token");
    localStorage.removeItem("pos_user");
    window.location.href = "/login";
    throw new Error("Session expired");
  }
  if (!response.ok) {
    let message = "ດາວໂຫຼດຂໍ້ມູນບໍ່ສຳເລັດ";
    try {
      const data: { detail?: string } = await response.json();
      message = data.detail || message;
    } catch {
      // Keep the generic message when the server does not return JSON.
    }
    throw new Error(message);
  }

  const objectUrl = URL.createObjectURL(await response.blob());
  const link = document.createElement("a");
  link.href = objectUrl;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(objectUrl), 1000);
}
