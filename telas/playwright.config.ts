import { defineConfig } from "@playwright/test";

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
});
