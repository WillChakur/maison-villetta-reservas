/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** O número que recebe os pedidos, só dígitos. Serve para quando a API não responde. */
  readonly VITE_WHATSAPP_NUMERO: string;
}
