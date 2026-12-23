import {readFileSync} from 'node:fs'
import {createHash} from 'node:crypto'
import { defineConfig, type Plugin } from 'vite'
import vue from '@vitejs/plugin-vue'
// Preserve the browser host for Django's same-origin CSRF check.
const proxy = {'/api': {target: process.env.LULLOMI_API || 'http://127.0.0.1:8000',changeOrigin:false}}
const shell:Plugin={name:'lullomi-offline',apply:'build',enforce:'post',generateBundle(_,bundle){
 const paths=Object.keys(bundle).filter(k=>k.startsWith('assets/')&&!k.endsWith('.map')).sort().map(k=>'/'+k)
 const template=readFileSync('src/app/offline-worker.js','utf8')
 const version=createHash('sha256').update(JSON.stringify(paths)).update(template).update(readFileSync('index.html')).digest('hex').slice(0,16)
 const source=template.replace('__ASSET_LIST__', JSON.stringify(paths)).replace('__BUILD_ID__',JSON.stringify(version))
 this.emitFile({type:'asset',fileName:'offline.js',source})
}}
export default defineConfig({plugins:[vue(),shell],server:{proxy},preview:{proxy}})
