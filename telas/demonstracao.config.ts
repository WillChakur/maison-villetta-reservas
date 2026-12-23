import { defineConfig } from "@playwright/test";
import base from "./playwright.config.ts";

/** Roda contra o infra/compose.demo.yml, que tem outra senha e outras telas. */
export default defineConfig({ ...base, projects: [{ testMatch: "**/demonstracao.spec.ts" }] });
