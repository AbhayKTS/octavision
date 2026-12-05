import { defineConfig, loadEnv } from 'vite';
import fs from 'node:fs';

export default defineConfig(({mode}) => {
  const env = loadEnv(mode, process.cwd(), '');
  const key = env.OCTAVISION_TLS_KEY, cert = env.OCTAVISION_TLS_CERT;
  if (!!key !== !!cert) throw new Error('Set both OCTAVISION_TLS_KEY and OCTAVISION_TLS_CERT.');
  const proxyTarget = env.OCTAVISION_PROXY_TARGET;
  if (key && !proxyTarget) throw new Error('Set OCTAVISION_PROXY_TARGET for the local backend.');
  const options = {https: key ? {key:fs.readFileSync(key), cert:fs.readFileSync(cert)} : undefined,
    proxy: proxyTarget ? {'/api': {target:proxyTarget, changeOrigin:true}} : undefined};
  return {server:options, preview:options};
});
