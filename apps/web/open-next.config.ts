import { defineCloudflareConfig } from "@opennextjs/cloudflare";

// Defaults: no incremental cache. Every page here is per-user and fetched client-side.
export default defineCloudflareConfig();
