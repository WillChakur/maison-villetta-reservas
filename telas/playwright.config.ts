import { defineConfig } from "@playwright/test";
import { SESSAO } from "./testes/apoio.ts";

export default defineConfig({
  testDir: "testes",
  fullyParallel: true,
  timeout: 15_000,
  forbidOnly: Boolean(process.env.CI),
  reporter: "list",
  use: {
    baseURL: process.env.ENDERECO ?? "http://localhost",
    viewport: { width: 375, height: 812 },
    locale: "pt-BR",
    trace: "retain-on-failure",
  },
  projects: [
    {
      name: "hospede",
      testIgnore: ["**/login.spec.ts", "**/painel.spec.ts", "**/demonstracao.spec.ts"],
    },
    { name: "login", testMatch: "**/login.spec.ts" },
    {
      name: "painel",
      testMatch: "**/painel.spec.ts",
      dependencies: ["login"],
      use: { storageState: SESSAO },
    },
  ],
});
