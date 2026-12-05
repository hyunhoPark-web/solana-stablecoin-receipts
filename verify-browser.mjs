import { spawn } from "node:child_process";
import { createHash } from "node:crypto";
import { mkdtemp, readFile, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { resolve, join } from "node:path";
import { pathToFileURL } from "node:url";
import assert from "node:assert/strict";

const snapshot = resolve(process.argv[2]);
const screenshotVersion = process.argv[3] || "verification";
const temp = await mkdtemp(join(tmpdir(), "stablecoin-receipt-"));
const chrome = spawn("C:/Program Files/Google/Chrome/Application/chrome.exe", [
  "--headless=new","--no-first-run","--no-default-browser-check",
  "--remote-debugging-port=0", "--user-data-dir=" + temp, "about:blank"
], { stdio: "ignore", windowsHide: true });

async function until(read) {
  for (let tries=0; tries<80; tries++) {
    try {
      const result = await read();
      if (result) return result;
    } catch (error) {
      if (error.code && error.code !== "ENOENT") throw error;
    }
    await new Promise(resolve => setTimeout(resolve,100));
  }
  throw new Error("Browser verification timed out.");
}

let socket;
try {
  const portFile = await until(() => readFile(join(temp,"DevToolsActivePort"),"utf8"));
  const port = portFile.split("\n")[0];
  const targets = await (await fetch("http://127.0.0.1:" + port + "/json/list")).json();
  socket = new WebSocket(targets.find(target=>target.type==="page").webSocketDebuggerUrl);
  await new Promise((res,rej) => {
    socket.addEventListener("open",res,{once:true});
    socket.addEventListener("error",rej,{once:true});
  });
  let next = 1;
  const pending = new Map();
  socket.addEventListener("message",({data})=>{
    const packet = JSON.parse(data);
    const request = pending.get(packet.id);
    if (!request) return;
    pending.delete(packet.id);
    if (packet.error) request.reject(new Error(packet.error.message));
    else request.resolve(packet.result);
  });
  const call = (method,params={}) => new Promise((resolve,reject)=>{
    const id = next++;
    pending.set(id,{resolve,reject});
    socket.send(JSON.stringify({id,method,params}));
  });
  const evaluate = async expression => {
    const response = await call("Runtime.evaluate",{expression,returnByValue:true});
    if (response.exceptionDetails) throw new Error(response.exceptionDetails.exception?.description);
    return response.result.value;
  };
  const count = selector => evaluate("document.querySelectorAll(" + JSON.stringify(selector) + ").length");
  const content = id => evaluate("document.getElementById(" + JSON.stringify(id) + ").textContent");
  const screenshot = async name => {
    const {data} = await call("Page.captureScreenshot",{format:"png"});
    await writeFile(join(snapshot,screenshotVersion + "-" + name),Buffer.from(data,"base64"),{flag:"wx"});
  };
  await call("Emulation.setDeviceMetricsOverride",{width:1280,height:940,deviceScaleFactor:1,mobile:false});
  await call("Page.navigate",{url:pathToFileURL(join(snapshot,"index.html")).href});
  await until(async () => {
    return await evaluate('document.readyState === "complete" && document.getElementById("integrity")?.textContent === "Checksum verified on this device."');
  });
  assert.match(await content("identity-heading"),/^USDC/);
  assert.equal(await count("#top-pools > li"),5);
  assert.equal(await count("#other-pools > li"),15);
  assert.match(await content("compare-note"),/20 issuer-mint matches/);

  await evaluate('document.querySelector("[data-asset=PYUSD]").click()');
  assert.match(await content("identity-heading"),/^PYUSD/);
  assert.match(await content("supply"),/727,890,778.478269 tokens/);
  assert.match(await content("compare-note"),/18 issuer-mint matches/);
  assert.match(await content("excluded-share"),/99.24% of reserves reported by 19/);
  assert.equal(await count("#different-pools > li"),2);
  assert.equal(await evaluate('document.querySelector("[data-asset=PYUSD]").getAttribute("aria-pressed")'),"true");
  await screenshot("verified-desktop.png");
  await call("Emulation.setDeviceMetricsOverride",{width:390,height:844,deviceScaleFactor:1,mobile:true});
  await evaluate('document.getElementById("differences").click(); document.getElementById("compare-heading").scrollIntoView()');
  assert.equal(await evaluate('document.getElementById("differences").parentElement.open'),true);
  assert.equal(await evaluate('document.documentElement.scrollWidth === innerWidth && innerWidth === 390'),true);
  await screenshot("verified-mobile.png");

  await call("Page.setDownloadBehavior",{behavior:"allow",downloadPath:temp});
  await evaluate('document.getElementById("save").click()');
  const download = JSON.parse(await until(() => readFile(join(temp,"solana-stablecoin-receipt.json"),"utf8")));
  const original = JSON.parse(await readFile(join(snapshot,"receipt.json"),"utf8"));
  assert.deepEqual(download,original);
  assert.equal(createHash("sha256").update(download.canonical_json).digest("hex"),original.sha256);
  console.log("PASS desktop and mobile: 20 pools, correct mint and supply, same-symbol comparisons, SHA-256, and downloaded receipt.");
} finally {
  socket?.close();
  chrome.kill();
}

