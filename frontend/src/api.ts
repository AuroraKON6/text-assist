import type {
  AdaptResult,
  AuditJob,
  AuditResult,
  ExtractResult,
  Platform,
  PolishLevel,
  PolishResult
} from "./types";
import { buildApiUrl } from "./utils/url";

// 留空时使用相对路径 /api（Vite 代理或同域部署）；API Key 绝不能放入 VITE_ 变量
const API_BASE = import.meta.env.VITE_API_BASE_URL;

async function request<T>(path: string, body: unknown): Promise<T> {
  let response: Response;
  try {
    response = await fetch(buildApiUrl(API_BASE, path), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body)
    });
  } catch {
    throw new Error("无法连接后端服务，请确认后端已启动（127.0.0.1:8000）");
  }
  if (!response.ok) {
    let detail = `服务暂时不可用（${response.status}），请稍后重试`;
    try {
      const data = await response.json();
      if (data && typeof data.detail === "string") detail = data.detail;
    } catch {
      /* ignore body parse errors */
    }
    throw new Error(detail);
  }
  return (await response.json()) as T;
}

export const api = {
  audit(content: string): Promise<AuditResult> {
    return request<AuditResult>("/api/ai/audit", {
      content,
      contentType: "article",
      mediaType: null,
      attachments: []
    });
  },
  polish(content: string, level: PolishLevel): Promise<PolishResult> {
    return request<PolishResult>("/api/ai/polish", { content, level });
  },
  adapt(
    content: string,
    platform: Platform,
    requirements: string
  ): Promise<AdaptResult> {
    return request<AdaptResult>("/api/ai/adapt", {
      content,
      platform,
      requirements
    });
  },
  async extractFile(file: File): Promise<ExtractResult> {
    const form = new FormData();
    form.append("file", file);
    let response: Response;
    try {
      response = await fetch(buildApiUrl(API_BASE, "/api/files/extract"), {
        method: "POST",
        body: form
      });
    } catch {
      throw new Error("无法连接后端服务，请确认后端已启动（127.0.0.1:8000）");
    }
    if (!response.ok) {
      let detail = `文件解析失败（${response.status}）`;
      try {
        const data = await response.json();
        if (data && typeof data.detail === "string") detail = data.detail;
      } catch {
        /* ignore */
      }
      throw new Error(detail);
    }
    return (await response.json()) as ExtractResult;
  },
  createAuditJob(content: string): Promise<AuditJob> {
    return request<AuditJob>("/api/ai/audit/jobs", {
      content,
      contentType: "article",
      attachments: []
    });
  },
  async getAuditJob(jobId: string): Promise<AuditJob> {
    const response = await fetch(
      buildApiUrl(API_BASE, `/api/ai/audit/jobs/${jobId}`)
    );
    if (!response.ok) {
      throw new Error("任务不存在或已过期（服务重启会丢失任务）。");
    }
    return (await response.json()) as AuditJob;
  },
  cancelAuditJob(jobId: string): Promise<unknown> {
    return fetch(buildApiUrl(API_BASE, `/api/ai/audit/jobs/${jobId}`), {
      method: "DELETE"
    }).then((r) => r.json());
  }
};
