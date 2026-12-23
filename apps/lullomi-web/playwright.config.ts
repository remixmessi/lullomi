import {defineConfig} from '@playwright/test'
export default defineConfig({testDir:'e2e',workers:1, timeout:45000, use:{channel:process.env.PLAYWRIGHT_CHANNEL,baseURL:process.env.WEB_URL || 'http://127.0.0.1:5173',viewport:{width:1440,height:960}, locale:'zh-CN'}})
