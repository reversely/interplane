// A prediction owns its saved pixels. Never read an exploratory image or fit.
const names = {registered: "Aligned mean", serial: "Serial section", tem: "Other TEM",
    linear: "Linear", nearest: "Nearest", constant: "Flank mean"};
const sites = {};
const storage = "interplane.blind.v1";
const date = t => new Date(t).toLocaleString();
const number = n => n.toLocaleString();
const options = ids => ids.map(id => `<option value="${id}">${sites[id]}</option>`).join("");

export function openBlind(id = "") {
    if (document.querySelector("#blind-dialog")) return;
    const dialog = document.createElement("dialog");
    dialog.id = "blind-dialog";
    dialog.setAttribute("aria-labelledby", "blind-title");
    dialog.innerHTML = `
    <style>
    #blind-dialog{box-sizing:border-box;width:min(940px,96vw);max-width:96vw;max-height:94dvh;overflow:auto;
      background:#151b24;color:#e8eef4;border:1px solid #384453;border-radius:12px;padding:18px;
      margin:auto;font:14px/1.45 Instrument,system-ui,sans-serif;color-scheme:dark}
    #blind-dialog::backdrop{background:#0d1219}
    #blind-dialog [hidden]{display:none!important}
    #blind-dialog *{box-sizing:border-box}
    #blind-dialog h2{color:inherit;font-size:19px;margin:0;font-weight:600}
    #blind-dialog p{font-size:13px;color:#bfcada;margin:8px 0}
    #blind-dialog .line{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
    #blind-dialog .line>strong{color:#65e2c0}
    #blind-dialog .end{margin-left:auto}
    #blind-dialog button,#blind-dialog select{width:auto;max-width:100%;font:inherit;font-size:13px;
      background:#202935;border:1px solid #3c4959;min-height:34px;border-radius:6px;color:#e8eef4;
      cursor:pointer;padding:6px 11px;white-space:normal}
    #blind-dialog button:hover,#blind-dialog select:hover{border-color:#65e2c0}
    #blind-dialog button:disabled{opacity:.5;cursor:wait}
    #blind-dialog button.primary{background:#65e2c0;color:#0f1e1d;font-weight:650;border-color:transparent}
    #blind-dialog .strip{margin:13px 0;padding:12px 0;border-block:1px solid #324050}
    #blind-dialog .views{display:grid;grid-template-columns:1fr 1fr;gap:12px;margin:12px 0}
    #blind-dialog .views.narrow{grid-template-columns:1fr}
    #blind-dialog figure{margin:0;min-width:0}
    #blind-dialog figcaption{font-size:13px;margin-bottom:6px}
    #blind-dialog img,#blind-dialog .hidden-face{width:100%;height:auto;max-height:35dvh;display:block;object-fit:contain;background:#090e14}
    #blind-dialog .hidden-face{display:grid;place-items:center;color:#b4c2d1;border:1px dashed #536578;
      background:repeating-linear-gradient(135deg,#141c25,#141c25 8px,#18202b 8px,#18202b 10px)}
    #blind-dialog details{font-size:12px;color:#bfcada;overflow-wrap:anywhere}
    #blind-dialog summary{cursor:pointer;padding:5px 0;color:#e8eef4}
    #blind-dialog code{font-size:11px;color:#bfcada;white-space:normal}
    #blind-dialog table{font-size:13px;width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums}
    #blind-dialog th,#blind-dialog td{text-align:right;padding:5px;border-bottom:1px solid #354251}
    #blind-dialog th:first-child,#blind-dialog td:first-child{text-align:left}
    #blind-dialog tr.active{color:#65e2c0}
    #blind-dialog [role=status]:empty{display:none}
    #blind-dialog [role=status]{color:#65e2c0}
    #blind-dialog [role=alert]{color:#ffbe8e}
    @media(max-width:560px){
      #blind-dialog{padding:12px}
      #blind-dialog .views{grid-template-columns:1fr}
      #blind-dialog .hidden-face{max-height:70px}
      #blind-dialog .end{margin-left:0}
      #blind-dialog table{font-size:12px}
    }
    #blind-settings{display:grid;grid-template-columns:repeat(auto-fit,minmax(155px,1fr));gap:9px 14px;margin:14px 0}
    #blind-settings b,#blind-settings .refs{grid-column:1/-1}
    #blind-settings label{font-size:13px;align-items:stretch;display:flex;flex-direction:column;gap:4px}
    #blind-settings .refs label{flex-direction:row;align-items:center}
    #blind-settings b{font-size:14px;margin-top:6px}
    #blind-settings input{padding:6px 8px;min-width:0}
    </style>
    <div class="line">
      <h2 id="blind-title">Locked prediction</h2>
      <button class="end" id="blind-close">Close</button>
    </div>
    <div class="line strip">
      <label for="blind-site">Withhold</label>
      <select id="blind-site">
        <option value="">Choose a target…</option>
      </select>
      <button id="blind-new" hidden>New prediction</button>
      <select class="end" id="blind-history" aria-label="Saved predictions"></select>
    </div>
    <p id="blind-plan"></p>
    <form id="blind-settings" hidden></form>
    <button class="primary" id="blind-freeze" hidden>Freeze prediction</button>
    <p role="status"></p><p role="alert"></p>
    <div id="blind-body"></div>`;
    document.body.append(dialog);
    const $ = sel => dialog.querySelector(sel);
    const site = $("#blind-site"), saved = $("#blind-history"), body = $("#blind-body");
    const status = $("[role=status]"), error = $("[role=alert]");
    let trial = null, method, choices;
    function history() {
        saved.replaceChildren(new Option("Saved predictions", ""));
        try {
            for (const item of JSON.parse(localStorage.getItem(storage) || "[]")) {
                saved.add(new Option(item.name, item.id));
            }
        } catch { error.textContent = "Saved links are unavailable in this browser."; }
        saved.hidden = saved.options.length < 2;
        saved.value = trial?.id || "";
    }
    const form = $("#blind-settings");
    const field = (key, label, type="number") => `<label>${label}<input required type="${type}"
      ${type === "number" ? 'step="any"' : ""} id="blind-${key}" name="${key}"></label>`;
    const choose = (key,label,items) => `<label>${label}<select required id="blind-${key}" name="${key}">
      <option value="">Choose…</option>${items.map(k => `<option value="${k}">${key === "anchor" ? "S" : ""}${k}</option>`).join("")}</select></label>`;
    function plan() {
        const i = site.value;
        form.replaceChildren();
        form.hidden = !i || Boolean(trial);
        $("#blind-freeze").hidden = !i || Boolean(trial);
        $("#blind-new").hidden = !trial;
        $("#blind-plan").textContent = "";
        if (form.hidden) return;
        if (choices.sem.includes(i)) {
            const j = choices.faces.indexOf(i);
            const max = Math.min(j, choices.faces.length-1-j);
            $("#blind-plan").textContent = `Exclude S${i} from registration and fitting. Choose the same distance on both sides. Maximum distance is ${max}.`;
            form.innerHTML = field("lag","Flank distance · planes") + field("sigma","High-pass σ · px") + field("limit","Translation limit · px");
        } else {
            const meta = choices.tem[i];
            $("#blind-plan").textContent = `Choose a window in rows 0–${meta.height-1}. Guard rows stay hidden. Rank one window per reference using only the visible flanks. Group ${meta.group} is excluded.`;
            form.innerHTML = `
              <b>Withheld interval · ${meta.pitch.toFixed(3)} nm/px</b>
              ${field("start","First hidden row")}${field("end","First row after interval")}
              ${field("guard","Guard rows per side")}${field("radius","Half-width · nm")}
              <b>Other TEM fields · select one or more</b>
              <div class="line refs">${meta.references.map(k=>`<label><input type="checkbox" name="references" value="${k}" id="blind-${k}">${k}</label>`).join("")}</div>
              ${field("columns","Columns · px, comma separated","text")}${field("row","Reference row · px")}
              <b>Serial geometry · unpaired</b>
              ${choose("anchor","Anchor",choices.faces)}${field("station","Station · 0–"+(choices.stations-1))}
              ${choose("registration","Alignment",["raw","global","local"])}
              ${field("angles","Tilts · °, comma separated","text")}
              ${field("spacing","Assumed spacing · nm")}${field("slab","Slab · nm")}${field("depth","Depth · nm")}${field("ribbon","Ribbon · nm")}`;
        }
    }
    function settings() {
        const inputs = new FormData(form), result = {};
        for (const [k,v] of inputs) {
            if (k === "references") result[k] = inputs.getAll(k);
            else if (["angles","columns"].includes(k)) result[k] = v.split(",").map(x => x.trim() ? Number(x) : null);
            else result[k] = ["anchor","registration"].includes(k) ? v : Number(v);
        }
        return result;
    }
    function render() {
        const {lock, report, sha, score_sha, created, revealed} = trial;
        const [x,y,w,h] = lock.window_xywh;
        const [ox,oy] = lock.origin_xy;
        const pose = lock.serial_models?.[0]?.pose;
        const assumptions = pose ? `Station ${pose.station} · ${pose.anchor ? "S"+pose.anchor+" · " : ""}${pose.registration} · depth ${pose.depth} nm · ${pose.spacing} nm spacing · ${pose.slab} nm slab · ${lock.serial_models[0].ribbon_nm} nm ribbon` : "";
        const methods = Object.keys(names).filter(key => lock.images[key]);
        $("#blind-plan").hidden = Boolean(report);
        const references = lock.rankings ? `
          <p>Group ${lock.group} excluded from retrieval (${lock.excluded_fields.join(", ")}).
          Fit on rows ${lock.context_rows.join(", ")}. One pose per parent.</p>
          <p>Drawing-seeded track · ${assumptions}.
          Occupancy supplies a contrast estimate. Zero gain yields the flank mean.</p>
          <table><thead><tr><th>Parent</th><th>Pose</th><th>Gain</th><th>Weight</th><th>Ties</th></tr></thead>
            <tbody>${Object.entries(lock.rankings).flatMap(([kind,rows]) => rows.map(r =>
                `<tr><td>${r.parent}</td><td>${r.pose}${kind === "tem" ? " px" : "°"}</td>
                  <td>${r.gain.toFixed(3)}</td><td>${r.weight.toFixed(3)}</td><td>${r.ties.length}</td></tr>`
            )).join("")}</tbody></table>` : "";
        const measured = report ? `
          <table>
            <thead><tr><th>Method</th><th>MAE</th><th>RMSE</th><th>Gradient error</th></tr></thead>
            <tbody>${methods.map(key => {
                const m = report.metrics[key];
                return `<tr class="${key === method ? "active" : ""}"><td>${names[key]}</td>
                  <td>${m.mae.toFixed(2)}</td><td>${m.rmse.toFixed(2)}</td><td>${m.gradient_mae.toFixed(2)}</td></tr>`;
            }).join("")}</tbody>
          </table>
          <p>All methods share ${number(report.pixels)} pixels and ${number(report.gradients)} gradient samples.
          Lower values indicate closer agreement in grayscale intensity and change per pixel. Anatomy remains unverified.</p>` : "";
        body.innerHTML = `
          <div class="line">
            <strong>${lock.field} · ${report ? "Revealed" : "Frozen"}</strong>
            <select aria-label="Prediction method" id="blind-method">
             ${methods.map(key => `<option value="${key}">${names[key]}</option>`).join("")}
            </select>
            <button class="end" id="blind-verify">Verify replay</button>
            ${report ? "" : '<button class="primary" id="blind-reveal">Reveal and score</button>'}
          </div>
          ${lock.rankings ? `<p>Unpaired acquisitions · ${assumptions} · tilts ${lock.serial_models.map(m=>m.pose.angle).join(', ')}°</p>` : ""}
          <div class="views">
            <figure><figcaption>Prediction · ${w} × ${h} px</figcaption>
              <img alt="Frozen prediction" id="blind-prediction"></figure>
            <figure><figcaption>Acquired · ${lock.pitch_nm.toFixed(3)} nm/px</figcaption>
             ${report ? '<img alt="Revealed acquisition" id="blind-observed">'
                : `<div class="hidden-face" style="aspect-ratio:${w}/${h}">Withheld</div>`}
            </figure>
          </div>
          ${measured}
          <details><summary>Inputs, method and checksums</summary>
            ${references}
            <p id="blind-parameters"></p>
            <p>Native origin (${ox+x}, ${oy+y}) · ${number(lock.excluded)} pixels excluded at the borders.</p>
            <p>${lock.shift_xy ?
                `Translate the later face by (${lock.shift_xy.join(", ")}) px to match the earlier one. The aligned mean splits this shift equally. Linear averages raw pixels. Nearest uses the earlier face. The midpoint assumes equal spacing. Sources ${Object.keys(lock.sources).map(k=>"S"+k).join(" and ")}.`
                : `Linear joins rows ${lock.context_rows[1]} and ${lock.context_rows[2]}. Nearest copies the closer one. Each reference pool has its own weights.`}</p>
            <p>${lock.version} · frozen ${date(created)}<br><code>${sha}</code></p>
            ${Object.entries(lock.sources).map(([key,val]) => `<p>Source ${key}<br><code>${val}</code></p>`).join("")}
            ${report ? `<p>Revealed ${date(revealed)}<br><code>${score_sha}</code></p>` : ""}
            <button id="blind-export">Download evidence</button>
            <a href="/blind#${trial.id}" style="color:#65e2c0;margin-left:10px">Saved prediction link</a>
          </details>`;
        $("#blind-parameters").textContent = Object.entries(lock.settings || {}).map(([k,v])=>k+" "+v).join(" · ");
        $("#blind-prediction").src = "data:image/png;base64," + lock.images[method];
        if (report) $("#blind-observed").src = "data:image/png;base64," + report.observation;
        $("#blind-method").value = method;
        $("#blind-method").onchange = e => { method = e.target.value; render(); $("#blind-method").focus(); };
        $("#blind-verify").onclick = () => run("verify");
        if (!report) $("#blind-reveal").onclick = () => run("reveal");
        $("#blind-export").onclick = () => {
            const a = document.createElement("a");
            a.href = URL.createObjectURL(new Blob([JSON.stringify(trial)], {type:"application/json"}));
            a.download = `prediction-${trial.id}.json`;
            a.click();
            setTimeout(() => URL.revokeObjectURL(a.href), 1000);
        };
    }
    async function run(action) {
        const payload = action === "freeze" ? {site:site.value, settings:settings()} :
            action === "open" ? {id:saved.value || id} : {id:trial.id, sha:trial.sha};
        error.textContent = "";
        status.textContent = {freeze:"Fitting from permitted pixels…", open:"Opening evidence…",
            reveal:"Scoring the frozen prediction…", verify:"Replaying saved inputs…"}[action];
        const busy = value => dialog.querySelectorAll("input,select,button:not(#blind-close)").forEach(el => el.disabled = value);
        busy(true);
        try {
            const response = await fetch("/api/blind", {method:"POST", headers:{"Content-Type":"application/json",
                "X-Interplane":"1"}, body:JSON.stringify({action,...payload})});
            const data = await response.json();
            if (!response.ok) throw new Error(data.error || "Prediction operation failed");
            if (data.id !== trial?.id) method = data.lock.shift_xy ? "registered" : (data.lock.rankings ? "serial" : "linear");
            trial = data;
            site.value = trial.lock.site;
            plan();
            render();
            status.textContent = action === "verify" ? "Replay matched the saved bytes." : "";
            try {
                const prior = JSON.parse(localStorage.getItem(storage) || "[]").filter(item => item.id !== data.id);
                const name = `${sites[site.value]} · ${data.report ? "Revealed" : "Frozen"} · ${date(data.created)}`;
                localStorage.setItem(storage, JSON.stringify([{id:data.id,name},...prior]));
            } catch { error.textContent = "This browser could not save the experiment link."; }
            history();
        } catch (e) {
            error.textContent = e.message;
            status.textContent = "";
            saved.value = trial?.id || "";
        } finally { busy(false); }
    }
    function reset() {
        $("#blind-plan").hidden = false;
        trial = null;
        saved.value = "";
        body.replaceChildren();
        status.textContent = error.textContent = "";
        plan();
    }
    $("#blind-new").onclick = () => { site.value = ""; reset(); };
    site.onchange = reset;
    saved.onchange = () => saved.value ? run("open") : reset();
    $("#blind-freeze").onclick = () => { if (form.reportValidity()) run("freeze"); };
    form.onsubmit = e => { e.preventDefault(); run("freeze"); };
    $("#blind-close").onclick = () => dialog.close();
    dialog.addEventListener("close", () => dialog.remove(), {once:true});
    dialog.addEventListener("keydown", e => e.stopPropagation());
    history();
    plan();
    dialog.showModal();
    fetch("/api/blind", {method:"POST", headers:{"Content-Type":"application/json","X-Interplane":"1"},
        body:JSON.stringify({action:"options"})}).then(r=>r.json()).then(meta => {
        choices = meta;
        for (const k of meta.sem) sites[k] = "S"+k;
        for (const k of Object.keys(meta.tem)) sites[k] = k;
        site.innerHTML += `<optgroup label="SEM face">${options(meta.sem)}</optgroup><optgroup label="TEM interval">${options(Object.keys(meta.tem))}</optgroup>`;
        if (/^[0-9a-f]{32}$/.test(id)) run("open");
    }).catch(() => error.textContent="Target metadata unavailable.");
}

const standalone = document.getElementById("open-locked");
if (standalone) {
    standalone.onclick = () => openBlind();
    openBlind(location.hash.slice(1));
}
