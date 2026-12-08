/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** 业务后端根地址；留空使用相对路径 /api（Vite 代理或同域部署） */
  readonly VITE_API_BASE_URL?: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}
