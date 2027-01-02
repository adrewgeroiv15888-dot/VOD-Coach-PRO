(() => {
  "use strict";
  const q = (s) => document.querySelector(s),
    all = (s) => Array.from(document.querySelectorAll(s));
  const names = {
    review: "Обзор матча",
    demo: "Отчёт DEM",
    profile: "Игрок",
    weapons: "Оружие",
    utility: "Гранаты",
    economy: "Экономика",
    tactical: "Тактика",
    episodes: "Эпизоды",
    coach: "AI-тренер",
    compare: "Сравнение",
    replay: "2D Replay",
    "3d": "3D Replay",
    performance: "Динамика",
    training: "Тренировки",
    goals: "Цели",
    knowledge: "База знаний",
    history: "История",
    settings: "Настройки",
  };
  const paths = {
    review: "M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z",
    demo: "M5 2h10l4 4v16H5z M9 10h6M9 14h6M9 18h4",
    profile: "M16 7a4 4 0 1 1-8 0 4 4 0 1 1 8 0M4 21a8 7 0 0 1 16 0",
    weapons: "M2 9h20v4H2z M7 13l-2 6h4l2-6M15 13l2 5h-3l-2-5",
    utility: "M9 8V4h6v4M15 4h4l2 6M18 15a6 7 0 1 1-12 0 6 7 0 1 1 12 0M6 15h12",
    economy: "M2 5h20v14H2z M8 12a4 4 0 1 0 8 0 4 4 0 1 0-8 0",
    tactical: "M2 5l7-3 6 3 7-3v17l-7 3-6-3-7 3z M9 2v17M15 5v17",
    replay: "M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M10 8l6 4-6 4z",
    "3d": "M12 2l9 5v10l-9 5-9-5V7z M3 7l9 5 9-5M12 12v10",
    coach: "M12 2l3 7 7 3-7 3-3 7-3-7-7-3 7-3z",
    episodes: "M2 4h20v16H2z M6 4v16M18 4v16M10 9l4 3-4 3z",
    compare: "M3 7h17l-4-4M21 17H4l4 4",
    performance: "M3 20V3M3 20h18M6 14l5-6 4 3 6-7",
    training: "M2 8v8M6 5v14M18 5v14M22 8v8M6 12h12",
    goals: "M5 22V3h14l-3 5 3 5H5",
    history: "M3 12a9 9 0 1 0 3-7L3 8M3 3v5h5M12 7v5l4 2",
    knowledge: "M12 6Q8 2 2 4v15q6-2 10 2 4-4 10-2V4q-6-2-10 2v15",
    settings: "M3 6h7m4 0h7M3 17h12m4 0h2M10 4h4v4h-4zM15 15h4v4h-4z",
  };
  for (const b of all("#nav [data-page]")) {
    const key = b.dataset.page;
    b.firstElementChild.innerHTML = `<svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linejoin="round" stroke-linecap="round"><path d="${paths[key]}"/></svg>`;
  }
  const captainAllowed = document.body.dataset.captain !== "off";
  if (!captainAllowed) {
    q('#nav [data-page="knowledge"]').remove();
    all("[data-owner-only]").forEach(node=>node.remove());
  }
  q(".hud-topbar").insertAdjacentHTML(
    "afterbegin",
    '<button id="ti-fold" title="Свернуть меню" aria-label="Свернуть меню" aria-expanded="true">☰</button><div id="ti-context"></div><button id="ti-open">＋ Импорт DEM</button>',
  );
  const navEnglish = {
    review: "Match Overview", demo: "Demo Report", profile: "Player Stats",
    weapons: "Weapons", utility: "Utility", economy: "Economy", tactical: "Tactics",
    replay: "2D Replay", "3d": "3D Replay", coach: "AI Coach", episodes: "Key Moments",
    compare: "Comparison", performance: "Development", training: "Training",
    goals: "Goals", history: "History", knowledge: "Knowledge", settings: "Settings",
  };
  const display = document.createElement("article");
  display.className = "ti-box";
  display.id = "ti-display";
  display.innerHTML = `<h2>Рабочее пространство</h2>
    <div class="ti-row">
      <label>Язык навигации<select id="ti-lang"><option value="ru">Русский</option><option value="en">English</option></select></label>
      <label>Тема<select id="ti-theme"><option value="graphite">Графит</option><option value="contrast">Высокий контраст</option></select></label>
      <label>Начальная скорость 2D<select id="ti-speed">${all(".replay-speed").map(b=>`<option value="${b.dataset.speed}">×${b.dataset.speed}</option>`).join("")}</select></label>
    </div><small role="status">Настройки действуют на этом устройстве.</small>`;
  q("#page-settings .intro").after(display);
  const roleSettings=document.createElement("div");
  display.after(roleSettings);
  const preference = key => {
    try { return localStorage.getItem("ti." + key); } catch { return null; }
  };
  function save(key, value) {
    try { localStorage.setItem("ti." + key, value); }
    catch { display.querySelector("small").textContent = "Хранилище недоступно. Изменения действуют до перезагрузки."; }
  }
  let labels = names;
  function applyDisplay() {
    document.getElementById("ti").dataset.theme = q("#ti-theme").value;
    labels = q("#ti-lang").value === "en" ? navEnglish : names;
    for (const b of all("#nav [data-page]")) {
      const label = labels[b.dataset.page];
      b.title = b.lastElementChild.textContent = label;
      b.setAttribute("aria-label", label);
    }
    const header = q("#ti-context strong");
    if (header) header.textContent = labels[active];
    for (const b of all(".aq-shortcuts button")) b.textContent = labels[b.dataset.go];
  }
  for (const key of ["lang","theme","speed"]) {
    const field = q("#ti-" + key);
    const value = preference(key) || (key === "speed" ? "1" : field.value);
    if ([...field.options].some(o=>o.value===value)) field.value = value;
    field.onchange = () => {
      save(key, field.value);
      applyDisplay();
      if (key === "speed") q(`.replay-speed[data-speed="${field.value}"]`)?.click();
    };
  }
  applyDisplay();
  if (preference("speed")) q(`.replay-speed[data-speed="${q("#ti-speed").value}"]`)?.click();
  function toggleSidebar() {
    const folded = q("#appLayout").classList.toggle("folded");
    q("#ti-fold").setAttribute("aria-expanded", String(!folded));
    q("#ti-fold").title = folded ? "Развернуть меню" : "Свернуть меню";
    q("#ti-fold").setAttribute("aria-label", q("#ti-fold").title);
  }
  q("#ti-fold").onclick = () => {
    toggleSidebar();
    save("folded", String(q("#appLayout").classList.contains("folded")));
  };
  if (preference("folded") === "true") toggleSidebar();
  q("#ti-open").before(q("#close3d"));
  const shortcuts = document.createElement("div");
  shortcuts.className = "aq-shortcuts";
  q("#ti-open").before(shortcuts);
  q("#close3d").hidden = true;
  q("#ti-open").onclick = () => {
    page("review");
    q("#demoPath").focus();
    q(".aim-import").scrollIntoView({ block: "start" });
  };
  const box = (title, body) => `<article class="ti-box"><h2>${esc(title)}</h2>${body}</article>`;
  const grid = (...cells) => `<div class="ti-grid">${cells.join("")}</div>`;
  const note = (t) => `<p class="ti-note">${esc(t)}</p>`;
  const go = (id, label = names[id]) => `<button data-go="${id}">${esc(label)}</button>`;
  const row = (...cells) => `<div class="ti-row">${cells.join("")}</div>`;
  const fmt = (v) => (v == null ? "—" : typeof v === "number" ? Number(v.toFixed(2)) : v);
  const metrics = (values) =>
    `<div class="ti-kpis">${Object.entries(values)
      .map(([k, v]) => `<div><small>${esc(k)}</small><strong>${esc(fmt(v))}</strong></div>`)
      .join("")}</div>`;
  const pct = (v, max) => (max ? Math.min(100, Math.max(0, (100 * v) / max)) : 0);
  function bars(values, tone = "orange") {
    const max = Math.max(1, ...values.map((x) => Number(x[1]) || 0));
    return (
      values
        .map(
          ([label, n]) =>
            `<div class="ti-bar"><span>${esc(label)}</span><i style="--fill:${pct(n, max)}%;--tone:var(--${tone})"></i><b>${esc(fmt(n))}</b></div>`,
        )
        .join("") || note("Нет наблюдений")
    );
  }
  function ring(n, total, tone = "orange") {
    return `<div class="ti-ring" style="--fill:${pct(n, total)}%;--tone:var(--${tone})">${total ? Math.round(pct(n, total)) + "%" : "—"}</div>`;
  }
  // The legend and the arcs share a denominator, including the long tail.
  function distribution(values, unit) {
    const ordered = values.filter(([, v]) => Number.isFinite(v) && v > 0).sort((a, b) => b[1] - a[1]);
    const sum = (rows) => rows.reduce((n, [, v]) => n + v, 0);
    const total = sum(ordered);
    if (!total) return note("Нет наблюдений");
    const groups = ordered.slice(0, 5);
    if (ordered.length > 5) groups.push(["Другие", sum(ordered.slice(5))]);
    const colors = ["var(--orange)", "var(--blue)", "#58c6af", "var(--gold)", "#af9bf9", "#7c8ca4"];
    let acc = 0;
    const stops = groups.map(([, v], i) => {
      const start = pct(acc, total);
      acc += v;
      return colors[i] + " " + start + "% " + pct(acc, total) + "%";
    });
    return `<div class="breakdown"><div class="wheel" style="--slices:conic-gradient(${stops.join(",")})"><strong>${total}</strong><small>${esc(unit)}</small></div>
      <div class="legend">${groups.map(([name, v], i) => `<div style="--series:${colors[i]}">${gun(name)}<span>${esc(name)}</span><b>${v}</b><small>${Math.round(pct(v, total))}%</small></div>`).join("")}</div></div>`;
  }
  let plotId = 0;
  function chart(points, tone = "orange") {
    const id = "curve-" + ++plotId;
    if (points.length < 2) return note("Для графика нужно минимум два наблюдения");
    const max = Math.max(1, ...points),
      xy = points.map((v, i) => [(i * 400) / (points.length - 1), 90 - (v * 80) / max]);
    return `<svg class="ti-chart" viewBox="-4 0 408 100" preserveAspectRatio="none" style="color:var(--${tone})"><defs><linearGradient id="${id}" x2="0" y2="1"><stop stop-color="currentColor" stop-opacity=".46"/><stop offset="1" stop-color="currentColor" stop-opacity="0"/></linearGradient></defs><path stroke-dasharray="4 4" d="M0 10H400M0 50H400M0 90H400" stroke="#313945"/><polygon fill="url(#${id})" points="0,90 ${xy.join(" ")} 400,90"/><polyline points="${xy.join(" ")}" fill="none" stroke="currentColor" stroke-width="2" vector-effect="non-scaling-stroke"/>${xy.map(([x, y], i) => `<circle cx="${x}" cy="${y}" r="2.6" fill="currentColor"><title>${i + 1} · ${fmt(points[i])}</title></circle>`).join("")}</svg>`;
  }
  let active = "review",
    mapData = null,
    loaded = null,
    archive = [];
  const mine = (id = selected) =>
    (analysis.kills || []).filter(
      (k) => String(k.attacker) === String(id) && k.is_duel !== false && k.attacker_side !== k.victim_side,
    );
  const count = (rows, key) => rows.filter(key).length;
  const result = (w, l) => (w > l ? "Победа" : w < l ? "Поражение" : "Ничья");
  function strip(rounds, bySide = false) {
    return (
      `<div class="${bySide ? "side-rounds" : "ti-rounds"}">${rounds.map((r) => `<button data-jump="${Number(r.round)}" title="${esc(r.score?.join(":") || "—")} · ${esc(r.win_reason || "Причина неизвестна")} · Раунд ${Number(r.round)} · ${r.won == null ? "—" : r.won ? "Победа" : "Поражение"}" style="--tone:${r.winner_side === "CT" ? "var(--blue)" : r.winner_side === "T" ? "var(--orange)" : "#888"};--h:${r.won ? 100 : 62}%">${Number(r.round)}</button>`).join("")}</div>` +
      note("Победитель раунда · синий CT / оранжевый T. Высокие столбцы — победы игрока.")
    );
  }
  const normalize = (w) =>
    String(w || "")
      .toLowerCase()
      .replace(/^weapon_/, "")
      .replace(/[^a-z0-9]/g, "");
  const aliases = {
    m4a4: "m4a1",
    m4a1s: "m4a1_silencer",
    m4a1silencer: "m4a1_silencer",
    usps: "usp_silencer",
    uspsilencer: "usp_silencer",
    glock18: "glock", hkp2000:"p2000", usp:"usp_silencer",
    deserteagle: "deagle",
    dualberettas: "elite",
    galilar: "galilar",
    incendiary: "inferno", incendiarygrenade:"inferno", incgrenade:"inferno",
    ppbizon:"bizon", sg553:"sg556", zeusx27:"taser", decoygrenade:"decoy",
    molotov: "inferno",
    smoke: "smokegrenade",
    flash: "flashbang",
    he: "hegrenade",
  };
  const weapons = new Set(
    "ak47 aug awp bizon cz75a deagle decoy elite famas fiveseven flashbang g3sg1 galilar glock hegrenade inferno knife m249 m4a1 m4a1_silencer mac10 mag7 mp5sd mp7 mp9 negev nova p2000 p250 p90 revolver sawedoff scar20 sg556 smokegrenade ssg08 taser tec9 ump45 usp_silencer xm1014".split(
      " ",
    ),
  );
  function gun(w) {
    const key = aliases[normalize(w)] || normalize(w);
    return weapons.has(key) ? `<img class="ti-gun" alt="" src="/3d-viewer/equipment-icons/${key}.svg">` : "";
  }
  function equipmentIcon(name, label=name) {
    const key=aliases[normalize(name)]||normalize(name);
    if(!weapons.has(key)&&!["armor","armorhelmet","defuser"].includes(key))return esc(label);
    const file=key==="armorhelmet"?"armor_helmet":key;
    return `<img class="gear-icon" src="/3d-viewer/equipment-icons/${file}.svg" alt="${esc(label)}" title="${esc(label)}">`;
  }
  function armorState(armor, helmet) {
    if(!Number.isFinite(armor)||armor<0)return ["","Броня неизвестна"];
    if(!armor)return ["","Без брони"];
    return helmet===true ? ["armorhelmet","Броня и шлем"] :
      helmet===false ? ["armor","Броня без шлема"] : ["","Броня есть, шлем неизвестен"];
  }
  function radarInventory(p) {
    const items=String(p.inventory||"").split(",").map(x=>x.trim()).filter(Boolean);
    const helmet=items.includes("Kevlar + Helmet")?true:items.includes("Kevlar Vest")?false:null;
    const [key,armor]=armorState(p.armor,helmet);
    const guns=items.filter(w=>!["Kevlar + Helmet","Kevlar Vest"].includes(w));
    if(p.active_weapon && !guns.includes(p.active_weapon))guns.unshift(p.active_weapon);
    const icons=guns.map(w=>equipmentIcon(w));
    if(p.has_defuser)icons.push(equipmentIcon("defuser","Набор для обезвреживания"));
    if(p.has_bomb)icons.push(equipmentIcon("c4","C4"));
    return {armor, badge:key?equipmentIcon(key,armor):"", icons:icons.join("")||"—",
      title:[armor,...guns].join(" · ")};
  }
  function loadout(p) {
    const [key,armor]=armorState(p.armor,p.helmet);
    const gear=p.weapons.map(w=>equipmentIcon(w));
    if(!gear.length)gear.push("Оружие не зафиксировано");
    // A snapshot cannot distinguish a pickup from a spawn or a paid replacement.
    const starter=p.weapons.map(normalize).find(k=>p.side==="T"?["glock","glock18"].includes(k):
      p.side==="CT"&&["usp","usps","uspsilencer","p2000","hkp2000"].includes(k));
    if(starter){
      const label=p.side==="T"?"Glock-18":starter.includes("2000")?"P2000":"USP-S";
      gear.push(`<small title="Подбор или повторную покупку нельзя определить по инвентарю">Стартовая выдача ${label} · бесплатно ($0)</small>`);
    }
    gear.push(key?equipmentIcon(key,armor+" · "+p.armor):esc(armor));
    if(p.kit===true)gear.push(equipmentIcon("defuser","Набор для обезвреживания"));
    if(p.kit==null && p.side==="CT")gear.push("Набор неизвестен");
    return '<span class="gear-list">'+gear.join(" ")+'</span>';
  }
  function arsenal(id) {
    const stats = new Map();
    function add(name, key, value = 1) {
      const k = aliases[normalize(name)] || normalize(name);
      if (!k || typeof name!=="string") return;
      if (!stats.has(k)) stats.set(k, { name, k: 0, d: 0, shots: 0, hp: null });
      const row=stats.get(k);
      row[key]=(row[key]??0)+value;
    }
    // Use the same report and round bounds for both sides of the event list.
    const valid=e=>reviewRound({player:id,round:e.round,tick:e.tick});
    const opposed=(a,b)=>["CT","T"].includes(a)&&["CT","T"].includes(b)&&a!==b;
    // Preserve the selected player's weapon label when an opponent used an alias first.
    const duels=(analysis.kills||[]).filter(k=>k && (k.attacker===id || k.victim===id) &&
      k.attacker!==k.victim && k.is_duel!==false && !k.teamkill &&
      opposed(k.attacker_side,k.victim_side) && valid(k));
    for (const k of duels) if(k.attacker===id) add(k.weapon,"k");
    for (const k of duels) if(k.victim===id) add(k.weapon,"d");
    for (const e of analysis.shot_events || []) {
      const f=e?.fields;
      if (e?.event==="weapon_fire" && f && (f.steamid||f.player_steamid)===id &&
          (!f.player_steamid||f.player_steamid===id) && valid(e)) add(f.weapon,"shots");
    }
    for (const e of analysis.damage_events || []) {
      const f=e?.fields;
      if (e?.event!=="player_hurt" || f?.attacker_steamid!==id || !f.victim_steamid ||
          f.victim_steamid===id || !opposed(f.attacker_side,f.victim_side) || !valid(e)) continue;
      const hp=f.dmg_health_taken??f.dmg_health;
      if(Number.isSafeInteger(hp)&&hp>=0) add(f.weapon,"hp",hp);
    }
    return [...stats.values()].sort((a, b) => b.k - a.k || b.hp - a.hp);
  }
  function radar(paths, preview = false) {
    if (!mapData?.image) return note("Нет доступного радара");
    const t = mapData.transform || {},
      project = (p) => [(p.x - t.pos_x) / t.scale, (t.pos_y - p.y) / t.scale];
    return `<div class="ti-map">${preview ? "" : '<img alt="Радар" src="' + esc(mapData.image) + '">'}<svg viewBox="0 0 1024 1024">${paths
      .map((path, i) => {
        const pts = path.map(project).filter((pair) => pair.every(Number.isFinite));
        if (!pts.length) return "";
        const [x, y] = pts.at(-1);
        if (preview && i > 0) {
          const p = path[0],
            color =
              p.steamid === selected
                ? "white"
                : String(p.side).toLowerCase() === "ct"
                  ? "#69adff"
                  : "#ff782e";
          return `<circle cx="${x}" cy="${y}" r="${p.steamid === selected ? 29 : 19}" fill="${color}" stroke="#0a1018" stroke-width="7"><title>${esc(p.name)}</title></circle>`;
        }
        return `<g stroke="${["#ffaa55", "#69adff", "#ff7852", "#b490ef"][i % 4]}"><polyline points="${pts.join(" ")}" fill="none" stroke-width="4"/><circle cx="${x}" cy="${y}" r="10" stroke-width="6" fill="#11151a"/></g>`;
      })
      .join("")}</svg></div>`;
  }
  function initials(name, team=false) {
    const clean = String(name || "").replace(/[\p{Cc}\p{Bidi_Control}]/gu,"").trim();
    const chars = typeof Intl.Segmenter === "function"
      ? Array.from(new Intl.Segmenter().segment(clean), x=>x.segment) : Array.from(clean);
    return chars.slice(0,team?2:1).join("").toUpperCase() || "?";
  }
  function badge(key, name, team = false, tone = "orange") {
    const id = "vod-art-" + key;
    let src;
    try {
      src = localStorage.getItem(id);
    } catch {}
    const custom = !!src;
    const remote = team ? null : faceitNames?.[key]?.avatar;
    if (!src && /^https:\/\/distribution\.faceit-cdn\.net\//i.test(remote || "")) src = remote;
    const mark = initials(name, team);
    return `<div class="art-slot"><label class="identity ${team ? "crest" : ""}" style="--ink:var(--${tone})" title="Выбрать локальное изображение PNG, JPEG или WebP">
      <b>${esc(mark)}</b>${src ? `<img alt="" referrerpolicy="no-referrer" src="${esc(src)}">` : ""}
      <input type="file" aria-label="Изображение · ${esc(name)}" data-art="${esc(id)}" accept="image/png,image/jpeg,image/webp"></label>
      <button type="button" class="reset-art" aria-label="Сбросить изображение · ${esc(name)}" ${custom ? "" : "hidden"}>×</button></div>`;
  }
  document.addEventListener("click", (e) => {
    if (!e.target.matches(".reset-art")) return;
    const slot = e.target.parentElement,
      input = slot.querySelector("input");
    try {
      localStorage.removeItem(input.dataset.art);
    } catch {
      return alert("Не удалось сбросить изображение");
    }
    for (const field of all("[data-art]")) {
      if (field.dataset.art !== input.dataset.art) continue;
      const parent = field.closest(".art-slot");
      parent.querySelector("img")?.remove();
      parent.querySelector("button").hidden = true;
      field.value = "";
      const remote = faceitNames?.[field.dataset.art.slice(8)]?.avatar;
      if (/^https:\/\/distribution\.faceit-cdn\.net\//i.test(remote || "")) {
        const img = new Image();
        img.referrerPolicy = "no-referrer";
        img.alt = "";
        img.src = remote;
        field.before(img);
      }
    }
  });
  document.addEventListener(
    "error",
    (e) => {
      if (e.target.matches?.(".identity img")) e.target.remove();
    },
    true,
  );
  document.addEventListener("change", (e) => {
    const input = e.target,
      id = input.dataset.art;
    if (!id) return;
    const file = input.files[0];
    if (!file) return;
    if (!/^image\/(png|jpeg|webp)$/.test(file.type) || file.size > 524288)
      return alert("Выберите PNG, JPEG или WebP до 512 КБ");
    const reader = new FileReader();
    reader.onload = () => {
      const img = new Image();
      img.onload = () => {
        try {
          localStorage.setItem(id, reader.result);
        } catch {
          return alert("Недостаточно места для изображения");
        }
        for (const el of all("[data-art]"))
          if (el.dataset.art === id) {
            el.parentElement.querySelector("img")?.remove();
            el.before(img.cloneNode());
            el.closest(".art-slot").querySelector("button").hidden = false;
          }
      };
      img.onerror = () => alert("Изображение не читается");
      img.src = reader.result;
    };
    reader.readAsDataURL(file);
  });
  function coverClass(map) {
    const index = ["dust2", "inferno", "nuke", "ancient", "anubis", "overpass", "train", "vertigo"].indexOf(
      String(map).replace(/^de_/, ""),
    );
    return index >= 0 ? "panorama strip-" + index : map === "de_mirage" ? "mirage" : "";
  }
  function scoreboard(a, teams) {
    const {w,l,known,label}=matchOutcome(teams);
    const mine = teams.teamForPlayer[selected],
      other = mine === "A" ? "B" : "A";
    function side(key, tone) {
      if (!mine) return "";
      const name = teams["label" + key];
      return `<div class="squad">${badge(
        "team-" +
          Object.keys(teams.teamForPlayer)
            .filter((id) => teams.teamForPlayer[id] === key)
            .sort()
            .join("-"),
        name,
        true,
        tone,
      )}<strong>${esc(name)}</strong></div>`;
    }
    return `<div class="match-cover ${coverClass(a.map_name)}">
      <div class="match-line">${side(mine, "orange")}<div class="result-line">
      <small>${esc(
        String(a.map_name || "")
          .replace(/^de_/, "")
          .toUpperCase(),
      )} · ${a.rounds.length} РАУНДОВ</small>
      <strong>${known ? w + " <i>:</i> " + l : "—"}</strong>
      <small>${label}</small></div>${side(other, "blue")}</div>
      ${row(go("demo"), go("episodes"), go("replay"), go("3d"))}</div>`;
  }
  function spider(x, y, tone) {
    const axes = [
      ["Фраги", "kills"],
      ["ADR", "adr"],
      ["HS %", "hsPct"],
      ["KAST", "kast"],
      ["Помощь", "assists"],
    ];
    if (axes.some(([, k]) => [x[k], y[k]].some((v) => v == null || !Number.isFinite(Number(v))))) return "";
    const point = (i, r) => [
      150 + Math.sin((i * Math.PI * 2) / 5) * r,
      115 - Math.cos((i * Math.PI * 2) / 5) * r,
    ];
    const shape = (scale) => axes.map(([, k], i) => point(i, scale(k)).join(",")).join(" ");
    return `<svg class="duel-chart" viewBox="0 0 300 230" role="img" aria-label="Доля лучшего показателя пары по каждой оси" style="color:var(--${tone})">
      ${[20, 40, 60, 80].map((r) => `<polygon points="${shape(() => r)}" fill="none" stroke="#394454"/>`).join("")}
      <polygon points="${shape((k) => (80 * Number(x[k])) / (Math.max(x[k], y[k]) || 1))}" fill="currentColor" fill-opacity=".26" stroke="currentColor" stroke-width="2"/>
      ${axes
        .map(([label, k], i) => {
          const [cx, cy] = point(i, 103);
          return `<text x="${cx}" y="${cy}" fill="#dbe4ef" font-size="11" text-anchor="middle">${label} ${esc(x[k])}</text>`;
        })
        .join("")}</svg>`;
  }
  function timelineWarning(report) {
    if (report.timeline?.unavailable === "telemetry_sidecar") {
      const state = report.timeline.status === "partial" ? "Шкала событий неполная." : "Шкала событий недоступна.";
      return '<div class="evidence" role="alert">' + state +
        " Восстановите файл телеметрии (sidecar) из резервной копии и откройте матч снова или повторно импортируйте DEM.</div>";
    }
    const d = report.timeline?.diagnostics;
    if (!d?.skipped) return "";
    const labels = {kills: "убийства", shot_events: "выстрелы", damage_events: "урон",
      grenade_trajectories: "гранаты", bomb_events: "бомба", blind_events: "ослепления"};
    const missing = Object.entries(d.sources).filter(([, v]) => v.skipped)
      .map(([k, v]) => (labels[k] || k) + " — " + v.skipped).join(", ");
    return note("Неполная шкала событий. В индексе " + d.indexed + ", пропущено " +
      d.skipped + " (" + missing + ").");
  }

  function scoreAudit(a) {
    const rows = scoreRows(a);
    if (!rows.some(([,p])=>p.damage_audit)) return "";
    const columns = [
      ["Игрок","Имя из DEM"], ["Раунды","Сыгранные раунды игрока, знаменатель ADR и KAST"],
      ["A CS2","Ассисты на табло CS2 на конец последнего раунда"],
      ["A бой","Ассисты по событиям до исхода включительно"],
      ["Из них флеш","Боевые ассисты с признаком AssistedFlash. Уже входят в A бой"],
      ["A после","Ассисты после исхода раунда, отдельно от A бой"],
      ["HP CS2","Урон противникам на табло CS2 на конец последнего раунда"],
      ["HP бой","Восстановленная потеря HP противников до исхода включительно"],
      ["HP после","Восстановленная потеря HP противников после исхода"],
      ["ADR CS2","HP CS2 / сыгранные раунды"],
      ["ADR бой","HP бой / сыгранные раунды. Урон после исхода исключён"],
      ["Урон по попаданиям","Оценка урона из записей попаданий до исхода. Может отличаться от потери здоровья и от расчёта по его остатку."],
      ["ADR по попаданиям","Сумма урона по попаданиям до исхода, делённая на сыгранные раунды. Это альтернативный расчёт."],
      ["Проверка урона","Число записей против соперников. Проверяются суммы по игроку в записанных раундах. Пропуски в исходной DEM возможны"],
      ["KAST раунды","Раунды с убийством, боевым ассистом, выживанием или разменом смерти за 5,25 с"],
      ["KAST %","Доля таких раундов по событиям DEM. Каждый раунд учитывается один раз"]
    ];
    const data = rows.map(([id,p])=>{
      const b=p.scoreboard || {}, h=p.damage_audit || {};
      const hpChecked=["events","hp_only"].includes(h.coverage);
      const goChecked=["events","go_only"].includes(h.coverage);
      const raw=goChecked ? h.capped : h.observed_go ?? (h.capped>0 ? h.capped : null);
      const goADR=goChecked && Number.isFinite(raw) && p.rounds_played>0 ? raw/p.rounds_played : null;
      const label=({events:"Оба расчёта",go_only:"Только попадания",hp_only:"Только потеря здоровья",partial:"Неполно"})[h.coverage] || "Без проверки";
      const coverage=!a.player_stats?.[id] ? "Нет статистики" : label+(Number.isInteger(h.observed_hits) ? " · "+h.observed_hits : "");
      const values=[a.players?.[id]?.name || "Без имени",p.rounds_played,b.assists,h.live_assists,
        p.flash_assists,h.post_assists,b.total_damage,hpChecked?h.live_hp:null,h.coverage?h.post_hp:null,fmtOneDecimal(b.adr,b.total_damage,p.rounds_played),
        fmtOneDecimal(hpChecked?h.event_adr:null,h.live_hp,p.rounds_played),raw,fmtOneDecimal(goADR,raw,p.rounds_played),coverage,p.kast_rounds,fmtOneDecimal(p.kast)];
      return "<tr>"+values.map(x=>"<td>"+esc(fmt(x))+"</td>").join("")+"</tr>";
    }).join("");
    return '<details class="ti-box"><summary>Сверить табло и события · все игроки</summary>'+
      note("Источник — DEM. Формула FACEIT независимо не подтверждена. CS2 — табло в конце последнего раунда. Бой — потеря HP до исхода, после — отдельно. По попаданиям — отдельная оценка парсера до исхода. ADR — урон противникам за раунд. KAST вычислен по событиям. Прочерк — нет подтверждения. Проверка относится к записанным событиям. Для старого отчёта без проверки повторите импорт DEM.")+
      '<div class="table-wrap"><table><thead><tr>'+
      columns.map(([label,tip])=>'<th scope="col" title="'+esc(tip)+'">'+esc(label)+'</th>').join("")+
      "</tr></thead><tbody>"+data+"</tbody></table></div></details>";
  }

  function scoreRows(a) {
    const ids = new Set([...Object.keys(a.player_stats || {}), ...Object.keys(a.players || {})]);
    return [...ids].map(id=>[id,a.player_stats?.[id] || {}]);
  }

  function statSource(a, warningsOnly = false) {
    const rows = scoreRows(a).map(([,row])=>row);
    const reported = rows.filter(row => row.scoreboard_tick != null &&
      ["kills", "deaths", "assists", "adr", "kast_rounds"].every(k => Number.isFinite(row[k])) &&
      row.rounds_played === a.rounds.length);
    const wins = a.rounds.filter(r => r.won === true).length;
    const losses = a.rounds.length - wins;
    const high = Math.max(wins, losses), low = Math.min(wins, losses);
    const standardFinish = a.rounds.every(r=>typeof r.won==="boolean") &&
      ((high === 13 && low <= 11) ||
       (high >= 16 && (high - 16) % 3 === 0 && high - low >= 2 && high - low <= 4));
    const complete = reported.length === 10 && rows.length === 10 &&
      a.rounds.every((r,i) => r.round === i+1 && typeof r.won === "boolean");
    const legacy = a.analysis_version !== REPORT_VERSION
      ? note("Устаревшая статистика. Если есть исходная DEM, открой историю, выбери «Импорт заново» и того же игрока.") : "";
    if (warningsOnly) return legacy +
      (complete ? "" : note("Неполная статистика · часть показателей не подтверждена табло.")) +
      (standardFinish ? "" : note("Завершение MR12 не подтверждено. Показаны записанные раунды."));
    const ps = a.personal_stats || {};
    const hp = a.player_stats?.[a.steamid]?.damage_audit;
    const evidence = hp && !hp.coverage ? " Старый отчёт без проверки урона по игроку." : hp ? " Бой · ADR " + fmtOneDecimal(hp.event_adr) +
      ". После исхода · HP " + fmt(hp.post_hp) + ", A " + fmt(hp.post_assists) +
      (hp.unknown_hits ? ". Не восстановлен запас HP для событий: " + hp.unknown_hits : "") +
      ". Изменение здоровья может отличаться от урона в записи попадания." : "";
    const audit = ps.adr_source === "scoreboard" ? note(
      "Табло CS2 · A " + fmt(ps.assists) + " · ADR = " + fmt(ps.damage_total) + " / " +
      fmt(ps.rounds_played) + " = " + selectedADR(a) + ". По событиям парсера · A " +
      fmt(ps.event_assists) + ", урон " + fmt(hp && !hp.coverage ? null : ps.event_damage_total) +
      "." + evidence + " Флеш-ассисты входят в ассисты по событиям."
    ) : "";
    return audit + note((complete ? "K/D/A и ADR · табло CS2 на конец последнего раунда." :
      "Неполная статистика · полные данные табло и раундов у " + reported.length +
      " из " + rows.length + " игроков. Значения без табло рассчитаны по событиям и не подтверждены.") +
      (standardFinish ? "" : " Завершение MR12 не подтверждено. Показаны записанные раунды.") +
      " KAST по DEM — доля сыгранных раундов с убийством, ассистом, выживанием или разменом. Когда союзник убивает противника, размен получают все товарищи, погибшие от него за предыдущие 5,25 с. Данные FACEIT не загружались.");
  }

  function sources(report, audit = false) {
    return '<details class="aq-source"><summary>Источники метрик и сверка с табло</summary>' +
      statSource(report) + (audit ? scoreAudit(report) : "") + "</details>";
  }

  // Compare one rule at a time. Keep the native assistant (including flashes)
  // and window. Never infer survival from a missing victim in a partial ledger.
  function tradeComparison(a,p){
    const ledger=a.timeline?.diagnostics?.sources?.kills, rate=a.tick_rate;
    if(!Array.isArray(a.kills)||!Array.isArray(a.kill_events)||ledger?.skipped!==0||
       ledger.indexed!==a.kills.length||!Number.isSafeInteger(rate)||rate<=0||rate%4||
       !Number.isInteger(p.kast_rounds)||!Number.isFinite(p.kast))return null;
    const participant=id=>typeof id==="string"&&Object.hasOwn(a.players,id)&&a.players[id];
    const recorded=a.kill_events.filter(k=>k?.phase==="round");
    if(recorded.length!==a.kills.length)return null;
    const groups=a.rounds.map(()=>[]);
    for(const [i,k] of a.kills.entries()){
      const r=a.rounds[k?.round-1],copy=recorded[i];
      if(!r||!Number.isSafeInteger(k.round)||!Number.isSafeInteger(k.tick)||k.tick<r.freeze_end_tick||k.tick>r.end_tick||
         k.is_duel!==true||!participant(k.attacker)||!participant(k.victim)||k.attacker===k.victim||
         (k.assister!==null&&(!participant(k.assister)||[k.attacker,k.victim].includes(k.assister)))||
         !["round","tick","attacker","victim","assister","attacker_side","victim_side","is_duel"]
           .every(key=>Object.hasOwn(k,key)&&k[key]===copy[key]))return null;
      groups[k.round-1].push(k);
    }
    let assists=0,kills=0,deaths=0,base=0;
    const changed=[];
    for(const [i,rows] of groups.entries()){
      const r=a.rounds[i], sides=new Map([[selected,r.player_side]]),dead=new Set();
      if(r.round!==i+1||!knownResult(r)||r.time_known!==true||!(r.freeze_end_tick>r.start_tick)||
         !(r.end_tick>r.freeze_end_tick)||rows.length!==r.kills?.length)return null;
      const side=(id,s)=>{
        if(!["CT","T"].includes(s)||sides.has(id)&&sides.get(id)!==s)return false;
        sides.set(id,s);return true;
      };
      for(const k of rows){
        if(dead.has(k.victim)||k.attacker_side===k.victim_side||
           (k.assister!==null&&!side(k.assister,k.attacker_side))||
           !side(k.attacker,k.attacker_side)||!side(k.victim,k.victim_side))return null;
        dead.add(k.victim);
      }
      const frags=rows.filter(k=>k.attacker===selected).length;
      const help=rows.filter(k=>k.assister===selected).length;
      const loss=rows.find(k=>k.victim===selected);
      kills+=frags;assists+=help;deaths+=Number(!!loss);
      if(frags||help||!loss){base++;continue}
      const reply=rows.find(k=>k.victim===loss.attacker);
      if(!reply)continue;
      if(reply.tick<=loss.tick)return null;
      if(reply.tick-loss.tick>rate*5.25)continue;
      const victims=rows.filter(k=>k.attacker===loss.attacker&&k.tick>=loss.tick);
      if(victims.some(k=>k.tick>=reply.tick||k!==loss&&k.tick===loss.tick))return null;
      base++;
      if(victims.length>1)changed.push(r.round);
    }
    // KAST is credited only during live play. The final board can include
    // post-outcome kills. Never infer a missing live count from the difference.
    const stats=a.personal_stats,board=p.scoreboard;
    const keys=["kills","deaths","assists"];
    const live=Object.hasOwn(stats||{},"event_kills")||Object.hasOwn(stats||{},"event_deaths");
    if(live&&board){
      const end=a.rounds.at(-1);
      if(!Number.isSafeInteger(board.scoreboard_tick)||board.scoreboard_tick!==p.scoreboard_tick||
         stats.scoreboard_tick!==p.scoreboard_tick||board.scoreboard_tick<end.start_tick||
         board.scoreboard_tick>end.end_tick||keys.some(k=>!Number.isSafeInteger(p[k])||p[k]<0||
           board[k]!==p[k]||stats[k]!==p[k]))return null;
    }
    const totals=live&&board?keys.map(k=>stats["event_"+k]):keys.map(k=>p[k]);
    if([kills,deaths,assists].some((v,i)=>v!==totals[i])||base!==p.kast_rounds||
       Math.abs(p.kast-100*base/p.rounds_played)>.050001)return null;
    return {base,changed};
  }

  function methodComparison(a){
    const p=a.player_stats?.[selected],n=p?.rounds_played;
    if(a.analysis_version!==REPORT_VERSION||selected!==a.steamid||!a.players?.[selected]||
       !Number.isSafeInteger(n)||n<=0||!Array.isArray(a.rounds)||n!==a.rounds.length||
       !a.rounds.every(r=>r&&Number.isSafeInteger(r.start_tick)&&Number.isSafeInteger(r.end_tick))||
       a.local_coach?.partial!==false||!a.timeline||a.timeline.unavailable)return null;
    const h=p.damage_audit,b=p.scoreboard;
    const adr=h?.coverage==="events"&&h.unknown_hits===0&&a.personal_stats?.adr_source==="scoreboard"&&
      [h.live_hp,h.post_hp,h.capped,b?.total_damage].every(v=>Number.isSafeInteger(v)&&v>=0&&v<=1e6)&&
      b.total_damage===h.live_hp+h.post_hp&&b.total_damage===p.total_damage&&
      b.total_damage/n===p.adr&&b.scoreboard_tick===p.scoreboard_tick&&Number.isInteger(p.scoreboard_tick)&&
      p.scoreboard_tick>=a.rounds.at(-1).start_tick&&p.scoreboard_tick<=a.rounds.at(-1).end_tick;
    const trade=tradeComparison(a,p);
    if(!adr&&!trade)return null;
    return {n,changed:trade?.changed,values:[...(adr?[b.total_damage,h.capped,h.post_hp]:[null,null,null]),
      ...(trade?[trade.base,trade.base-trade.changed.length]:[null,null])]};
  }

  function combatNote(a){
    const stats=a.personal_stats,keys=["kills","deaths","assists"];
    if(!a.player_stats[selected].scoreboard||!Number.isSafeInteger(stats?.event_kills)||
       keys.every(k=>stats[k]===stats["event_"+k]))return "";
    return "Для KAST учтены события до исхода раунда. K/D/A до исхода — "+
      keys.map(k=>stats["event_"+k]).join("/")+", на табло — "+keys.map(k=>stats[k]).join("/")+". ";
  }

  function methodCard(a){
    const data=methodComparison(a);
    if(!data)return "";
    const {n,changed,values:[board,event,post,all,last]}=data;
    const adrLabel=hp=>fmtOneDecimal(hp/n,hp,n);
    const rows=[];
    if(board!=null)rows.push('<div><b>ADR</b> · Табло CS2 '+board+'/'+n+' = '+adrLabel(board)+
      ' · По попаданиям до исхода '+event+'/'+n+' = '+adrLabel(event)+
      '<small>Противники потеряли '+(board-post)+' HP до исхода и '+post+' после. В попаданиях записано '+event+' HP до исхода.</small></div>');
    if(all!=null)rows.push('<div><b>KAST</b> · Размен всей группы '+all+'/'+n+' = '+fmtOneDecimal(a.player_stats[selected].kast)+
      '% · Только последней жертвы '+last+'/'+n+' = '+fmtOneDecimal(last*100/n)+
      '%<small>'+combatNote(a)+'Если напарник убивает соперника, размен получают все погибшие от него за последние 5,25 с или только последний. Фраги, ассисты и выживание считаются одинаково. '+
      (changed.length?'Разница по раундам — '+changed.join(', ')+'.':'В этом матче итог одинаковый.')+'</small></div>');
    return '<details class="aq-methods"><summary>Как считаются твои показатели · '+[board!=null?'ADR':'',all!=null?'KAST':''].filter(Boolean).join(' и ')+'</summary>'+rows.join('')+
      '<small>Сравнение по DEM. Формула FACEIT не подтверждена.</small></details>';
  }

  function playerLine(a){
    const x=comparisonRows(a).find(r=>r.id===selected);
    const line=["kills","deaths","assists"].map(k=>x?.[k]??"—").join(" / ");
    return '<div class="aq-lineup">'+metrics({"K / D / A":line,ADR:x?.adr,"KAST %":x?.kast})+
      note("K/D/A и ADR · "+(x?.source||"нет сводки")+"   /   KAST · события DEM")+'</div>';
  }
  function overview() {
    const a=analysis,r=a.rounds||[],p=a.personal_stats||{};
    const frags=mine();
    const ranked=comparisonRows(a).filter(x=>x.kills!=null).sort((a,b)=>b.kills-a.kills);
    const teams=buildMatchTeamContext();
    const totals=matchOutcome(teams).order.map(key=>{
      const line=teamLine(key,teams);
      return note(teams["label"+key])+metrics({Убийства:line.kills,Смерти:line.deaths,Помощь:line.assists});
    }).join("");
    return (
      scoreboard(a, teams) + timelineWarning(a) + statSource(a, true) + methodCard(a) +
      '<div class="match-stats"><article class="ti-box">' +
      playerLine(a) +
      metrics({"K/D":p.kd,"Сыграно раундов":p.rounds_played}) +
      note("Фраги по раундам · события DEM") +
      roundGraph(playerRounds(a),"kills",q("#ti-lang").value==="en") +
      "</article>" +
      box("История раундов", strip(r) + go("tactical")) +
      "</div>" +
      grid(
        box("Команды · табло CS2", totals),
        box(
          "Лидеры по убийствам",
          ranked
            .slice(0, 4)
            .map(
              (v, i) =>
                `<div class="leader"><small>0${i + 1}</small><span>${esc(v.name)}</span><i style="--fill:${pct(v.kills, ranked[0].kills)}%"></i><b>${esc(v.kills)}</b></div>`,
            )
            .join("") || note("Нет статистики"),
        ),
        box(
          "Ключевые события",
          r
            .filter((x) => count(frags, (k) => k.round === x.round) >= 2)
            .slice(0, 3)
            .map(
              (x) =>
                `<p><button data-jump="${Number(x.round)}">Раунд ${Number(x.round)}</button>　${count(frags, (k) => k.round === x.round)} фрага</p>`,
            )
            .join("") || go("episodes"),
        ),
      ) + sources(a, true)
    );
  }
  function playerRounds(a) {
    const sid=String(a.steamid);
    const complete=Array.isArray(a.kills) && a.timeline?.status!=="partial" &&
      !a.timeline?.unavailable && a.timeline?.status!=="unavailable" && !a.timeline?.diagnostics?.sources?.kills?.skipped;
    return a.rounds.map(r=>{
      const events=(a.kills||[]).filter(k=>k.round===r.round);
      const kills=events.filter(k=>String(k.attacker)===sid && k.is_duel===true).length;
      const deaths=events.filter(k=>String(k.victim)===sid).length;
      const known=complete && !events.some(k=>String(k.attacker)===sid && k.is_duel==null);
      return {round:r.round,kills:known?kills:null,deaths:complete?deaths:null};
    });
  }
  function roundGraph(rows, key, en) {
    const human=v=>v==null?"—":String(v);
    const max=Math.max(1,...rows.map(r=>r[key]??0));
    if(!rows.length)return note(en?"No rounds":"Нет данных по раундам");
    return '<div class="round-graph" data-series="'+key+'">'+rows.map(r=>{
      const label=en?`Round ${r.round} — kills ${human(r.kills)} / deaths ${human(r.deaths)}`:
        `Раунд ${r.round} — убийств ${human(r.kills)} / смертей ${human(r.deaths)}`;
      return `<button data-jump="${Number(r.round)}" aria-label="${esc(label)}" style="--height:${100*r[key]/max}%">${r[key]==null?"?":"<i></i>"}</button>`;
    }).join("")+'<output aria-live="polite"></output></div>';
  }
  function graphHint(e) {
    const b=e.target.closest?.(".round-graph button");
    if(b)b.parentElement.querySelector("output").textContent=b.getAttribute("aria-label");
  }
  document.addEventListener("pointerover",graphHint);
  document.addEventListener("focusin",graphHint);
  // Desktop review only. Keep the event anchor separate from the clip boundaries.
  function reviewRound(e, requireRoster=true) {
    if (!e || !selected || selected!==analysis.steamid || e.player!==selected || (requireRoster&&!analysis.players?.[selected]) ||
        !Number.isSafeInteger(e.round) || e.round<1 || !Number.isSafeInteger(e.tick)) return null;
    const rows=analysis.rounds.filter(r=>r.round===e.round), r=rows[0];
    if (rows.length!==1 || !Number.isSafeInteger(r.start_tick) || !Number.isSafeInteger(r.end_tick) ||
        r.start_tick<0 || r.end_tick<=r.start_tick || e.tick<r.start_tick || e.tick>r.end_tick ||
        (e.side && r.player_side && e.side!==r.player_side)) return null;
    return r;
  }
  const knownResult=x=>["T","CT"].includes(x.player_side)&&["T","CT"].includes(x.winner_side)&&
      x.won===(x.player_side===x.winner_side);
  function reviewResult(r) {
    if(!knownResult(r))return "Итог раунда не подтверждён";
    const result=r.player_side+" · "+(r.won?"победа":"поражение");
    // rounds.score is cumulative AFTER the round, in the selected player's perspective.
    const prior=analysis.rounds.slice(0,r.round);
    if(prior.length!==r.round||prior.some((x,i)=>x.round!==i+1||!knownResult(x)))return result;
    const wins=prior.filter(x=>x.won).length;
    return result+(r.score?.[0]===wins&&r.score?.[1]===r.round-wins
      ? " · счёт после раунда "+wins+":"+(r.round-wins) : "");
  }
  function reviewFrames(e,r,rate) {
    const shot=e.kind==="awp_shot"||e.kind==="awp";
    let [left,right]=e.kind==="awp"?[e.evidence?.sample_tick,e.evidence?.after_tick]:
      Array.isArray(e.samples)?e.samples:[];
    const frames=[];
    // Use the desktop round index. Do not substitute a neighbour for a missing AWP sample.
    for(const p of snapshotsByRound.get(e.round)||[]){
      if(String(p.steamid)!==selected||!Number.isSafeInteger(p.tick)||
          p.tick<r.start_tick||p.tick>r.end_tick||p.tick<e.tick-rate/4||p.tick>e.tick+(shot?2.25:.25)*rate)continue;
      frames.push(p);
      if(shot)continue;
      if(p.tick<e.tick&&(left==null||left<p.tick))left=p.tick;
      if(p.tick>e.tick&&(right==null||right>p.tick))right=p.tick;
    }
    const unique=t=>{
      const hits=frames.filter(p=>p.tick===t);
      return hits.length===1&&(!hits[0].side||!r.player_side||hits[0].side===r.player_side)?hits[0]:null;
    };
    const a=left<=e.tick?unique(left):null;
    const b=right>e.tick?unique(right):null;
    const hp=p=>p&&Number.isInteger(p.health)&&p.health>=0&&p.health<=100&&
      (p.is_alive==null||p.is_alive===(p.health>0))?p.health+" HP":"—";
    const before=hp(a),after=hp(b);
    const facts=[(left===e.tick?"При событии ":"До ")+before+" → после "+after];
    let displacement=null;
    if(shot){
      const distance=e.kind==="awp"?e.evidence?.displacement:e.distance_xy;
      const measured=a&&b&&[a.x,a.y,b.x,b.y].every(Number.isFinite)&&a.is_alive===true&&b.is_alive===true&&
        right-e.tick>=2*rate&&!(analysis.kills||[]).some(k=>k.round===e.round&&k.victim===selected&&k.tick<=right);
      if(measured&&Number.isInteger(distance)&&distance>=0&&Math.abs(Math.hypot(b.x-a.x,b.y-a.y)-distance)<=.5){
        displacement=distance;
        facts.push("Смещение по прямой · "+distance+" ед.");
      }else facts.push("Недостаточно данных для сравнения двух позиций.");
    }
    return {facts,displacement,hasBefore:before!=="—",hasAfter:after!=="—"};
  }
  // Compare complete frames of the same roster. Never count a missing marker as dead.
  function reviewRoster(r,tick){
    const rows=(snapshotsByRound.get(r.round)||[]).filter(p=>p.tick===tick);
    if(!Number.isSafeInteger(tick)||rows.length!==10||new Set(rows.map(p=>p.steamid)).size!==10||
       !rows.some(p=>p.steamid===selected&&p.side===r.player_side)||
       !["T","CT"].every(side=>rows.filter(p=>p.side===side).length===5)||
       rows.some(p=>!/^\d+$/.test(p.steamid)||p.steamid==="0"||!analysis.players?.[p.steamid]||typeof p.is_alive!=="boolean"||
         (p.health!=null&&(!Number.isInteger(p.health)||p.health<0||p.health>100||p.is_alive!==(p.health>0)))))return null;
    return rows;
  }
  function siteFact(e,r){
    const f=e.evidence||{},plants=(analysis.bomb_events||[]).filter(x=>x.round===e.round&&x.event_type==="planted");
    const bomb=plants[0],rows=reviewRoster(r,e.tick);
    if(!Number.isSafeInteger(r.freeze_end_tick)||e.tick<r.freeze_end_tick||!rows||plants.length!==1||!Number.isSafeInteger(bomb.tick)||bomb.tick!==f.plant_tick||
       bomb.tick<r.freeze_end_tick||bomb.tick>r.end_tick||e.tick!==f.sample_tick||f.radius!==700||
       ![bomb.x,bomb.y,bomb.z].every(Number.isFinite)||!(bomb.x||bomb.y||bomb.z))return null;
    const alive=rows.filter(p=>p.is_alive);
    if(!alive.some(p=>p.steamid===selected)||alive.some(p=>![p.x,p.y,p.z].every(Number.isFinite)))return null;
    const near=alive.filter(p=>Math.hypot(p.x-bomb.x,p.y-bomb.y,p.z-bomb.z)<=f.radius);
    const own=near.filter(p=>p.side===r.player_side).length,enemy=near.length-own;
    if(own!==f.near_allies||enemy!==f.near_enemies)return null;
    const phase=e.tick<bomb.tick?"До установки":e.tick===bomb.tick?"При установке":"После установки";
    const facts=[phase+" · в радиусе 700 ед. от места установки — своих "+own+", соперников "+enemy+"."];
    const count=alive.filter(p=>p.side===r.player_side).length;
    const lead=count>alive.length-count;
    const meaning=lead&&own<enemy?
      "На карте у вас "+count+" в "+(alive.length-count)+", а у точки перевес у соперника.":"";
    const action=lead&&own===0&&enemy>0&&r.player_side==="CT"&&bomb.tick>=e.tick&&
      bomb.tick-e.tick<=analysis.tick_rate/4?
      "На ретейк заходите вместе. Так у второго будет шанс разменять первого.":"";
    return {facts,meaning,action,nearby:phase+" · своих "+own+", соперников "+enemy};
  }
  function reviewSwing(e,r,last){
    const rate=analysis.tick_rate,rows=snapshotsByRound.get(r.round)||[];
    let a=-Infinity,b=Infinity;
    for(const p of rows){
      if(p.tick<e.tick&&p.tick>=r.freeze_end_tick)a=Math.max(a,p.tick);
      if(p.tick>last&&p.tick<=r.end_tick)b=Math.min(b,p.tick);
    }
    if(e.tick-a>rate/4||b-last>rate/4)return "";
    const before=reviewRoster(r,a),after=reviewRoster(r,b);
    if(!before||!after)return "";
    const losses=(analysis.kills||[]).filter(k=>k.round===r.round&&a<k.tick&&k.tick<=b);
    if(!losses.length||losses.some(k=>!Number.isSafeInteger(k.tick)||k.tick<e.tick||k.tick>last)||
       new Set(losses.map(k=>k.victim)).size!==losses.length)return "";
    for(const k of losses){
      if(!before.some(p=>p.is_alive&&p.steamid===k.victim&&p.side===k.victim_side)||
         !before.some(p=>p.is_alive&&p.steamid===k.attacker&&p.side===k.attacker_side))return "";
    }
    if(before.some(p=>!after.some(q=>p.steamid===q.steamid&&p.side===q.side&&
       q.is_alive===(p.is_alive&&!losses.some(k=>k.victim===p.steamid)))))return "";
    const count=(list,own)=>list.filter(p=>p.is_alive&&(p.side===r.player_side)===own).length;
    const us=count(after,true),them=count(after,false);
    return {us,them,label:count(before,true)+" в "+count(before,false)+" → "+us+" в "+them};
  }
  function verifiedOpening(e){
    return e.kind==="opening"&&analysis.local_coach?.partial===false&&
      !analysis.local_coach.uncertain_rounds?.includes(e.round)&&
      !(analysis.kills||[]).some(k=>k.round===e.round&&k.tick<=e.tick&&
        (k.tick<e.tick||k.victim!==e.evidence?.victim));
  }
  function openingLossContext(e,r,rate){
    const fallback="Вы выиграли первую дуэль, но большинство в победу не превратили.";
    const plants=(analysis.bomb_events||[]).filter(x=>x.round===r.round&&x.event_type==="planted");
    const pt=plants[0]?.tick;
    if(r.player_side!=="CT"||plants.length!==1||!Number.isSafeInteger(pt)||pt<=e.tick||pt>r.end_tick)return fallback;
    const sample=(snapshotsByRound.get(r.round)||[]).reduce((t,p)=>p.tick<=pt&&p.tick>t?p.tick:t,-Infinity);
    const roster=pt-sample<=rate/4&&reviewRoster(r,sample);
    const kills=(analysis.kills||[]).filter(k=>k.round===r.round);
    if(!roster||kills.some(k=>k.tick>=sample&&k.tick<=pt))return fallback;
    const n=side=>roster.filter(p=>p.is_alive&&p.side===side).length;
    const atPlant=reviewSwing(e,r,kills.reduce((t,k)=>k.tick<sample?Math.max(t,k.tick):t,e.tick));
    if(!atPlant||atPlant.us!==n("CT")||atPlant.them!==n("T")||atPlant.us<=atPlant.them)return fallback;
    const final=reviewSwing(e,r,kills.reduce((t,k)=>Math.max(t,k.tick),pt));
    return "К установке вы вели "+atPlant.us+" в "+atPlant.them+"."+
      (final&&final.us<=final.them?" Перевес потеряли уже после установки.":"");
  }
  function reviewStory(e,r,end,partial){
    if(e.kind==="site"){
      const site=siteFact(e,r);
      if(site&&(partial||analysis.local_coach?.partial!==false||analysis.local_coach.uncertain_rounds?.includes(e.round)))site.action="";
      return site;
    }
    const shot=e.kind==="awp_shot"||e.kind==="awp";
    const events=(analysis.kills||[]).filter((k,i)=>k.round===e.round&&k.tick>=e.tick&&k.tick<=end&&
      (k.attacker===selected||k.victim===selected)&&coachDuel(k,r,i)&&
      ["CT","T"].includes(k.attacker_side)&&["CT","T"].includes(k.victim_side)&&
      (!r.player_side||(k.attacker===selected?k.attacker_side:k.victim_side)===r.player_side));
    const facts=[];
    let meaning="",action="";
    const simultaneous=t=>new Set(events.filter(k=>k.tick===t&&k.attacker===selected).map(k=>k.victim)).size;
    const next=Math.min(...events.filter(k=>k.tick>e.tick).map(k=>k.tick));
    const first=simultaneous(e.tick),extra=simultaneous(next);
    if(shot){
      const follow=(analysis.shot_events||[]).filter(s=>s.round===e.round&&s.tick>e.tick&&s.tick<=Math.min(next,end)&&ownAwp(s));
      const separate=follow.filter(s=>Number.isSafeInteger(s.tick)&&s.tick<next&&follow.filter(x=>x.tick===s.tick).length===1)
        .sort((a,b)=>a.tick-b.tick)[0];
      if(first)facts.push("В момент выстрела у тебя "+(first===1?"фраг.":"фрагов: "+first+"."));
      if(extra&&separate&&!first&&!partial&&events.some(k=>k.tick===next&&k.attacker===selected&&String(k.weapon).toLowerCase().replace(/^weapon_/,"")==="awp")){
        facts.push("До фрага ты успел снова выстрелить из AWP.");
        if(r.time_known!==false&&r.freeze_end_tick>r.start_tick){
          facts.push(roundTimeLabel(analysis,e.round,separate.tick)+" · повторный выстрел → "+
            roundTimeLabel(analysis,e.round,next)+" · фраг");
        }
        meaning="Поздний фраг не подтверждает попадание первым выстрелом.";
      }else if(separate)facts.push("Дальше ты снова выстрелил из AWP.");
    }else if(first||events.some(k=>k.tick===e.tick)){
      if(first>1)facts.push("Одновременные фраги · "+first);
      if(extra>1)facts.push(extra===2?"Следом ты снял ещё двоих одновременно.":"Следом ещё несколько фрагов одновременно.");
      else if(extra===1)facts.push("Следом у тебя ещё один фраг.");
      if(!partial&&r.time_known!==false&&Number.isSafeInteger(r.freeze_end_tick)&&e.tick>=r.freeze_end_tick&&analysis.local_coach?.partial===false&&!analysis.local_coach.uncertain_rounds?.includes(e.round)){
        const swing=reviewSwing(e,r,extra?next:e.tick);
        if(swing)facts.push(swing.label);
        if(swing&&first&&extra&&swing.us-swing.them>=2&&swing.them>0&&swing.them<=2&&
           !(analysis.kills||[]).some(k=>k.round===r.round&&k.victim===selected&&k.tick<=next)){
          meaning=swing.them===2?"Даже после размена один в один вы останетесь "+(swing.us-1)+" в 1.":"У соперника остался один игрок. Ему выгодно встречать вас по одному.";
          action="Если напарник рядом, играй с ним на размен. За следующим фрагом одному выходить незачем.";
        }else if(swing&&first&&verifiedOpening(e)&&knownResult(r)&&!r.won&&swing.us>swing.them){
          meaning=openingLossContext(e,r,analysis.tick_rate);
        }
      }
    }
    return {facts,meaning,action};
  }
  function reviewData(e,r,weaponTab=false) {
    const rate=analysis.tick_rate, timed=Number.isFinite(rate)&&rate>=1&&rate<=1024;
    const bounds=timed?episodeWindow(e):{start:e.tick,end:e.tick};
    const start=Math.ceil(bounds.start),end=Math.floor(bounds.end);
    const clock=timed&&r.time_known!==false&&r.freeze_end_tick>r.start_tick&&r.freeze_end_tick<r.end_tick?roundTimeLabel(analysis,e.round,e.tick):"—";
    const frames=timed?reviewFrames(e,r,rate):null;
    const partial=analysis.local_coach?.partial||analysis.timeline?.unavailable||
      ["partial","unavailable"].includes(analysis.timeline?.status);
    const story=reviewStory(e,r,end,partial||!timed||r.time_known===false);
    if(!story)return "";
    if((e.kind==="awp"||e.kind==="awp_shot")&&!story.facts.length&&
       frames?.displacement==null&&!partial&&!weaponTab)return "";
    if(weaponTab&&!story.facts.length){
      story.facts.push(frames?.displacement==null?"Записан выстрел. Для сравнения позиций не хватает данных.":
        frames.displacement===0?"При сравнении двух кадров позиция совпала в пределах округления.":
        "После выстрела ты оказался в другой точке карты.");
    }
    if(e.source==="kills"&&!story.facts.length)return "";
    const stats=frames?.facts.filter((_,i)=>i||frames.hasBefore||frames.hasAfter)||[];
    return {start,end,clock,story,stats,partial};
  }
  function reviewFacts(e,r,title,tacticIndex=null,context="",weaponTab=false) {
    const data=reviewData(e,r,weaponTab);
    if(!data)return "";
    const {start,end,clock,story,stats,partial}=data;
    const live=replayLiveTick(r);
    const from=Math.max(start,live??start);
    const button=(tick,label,attr="")=>`<button data-proof="2D" data-report-id="${esc(analysis.match_id)}" data-focus="${esc(selected)}" data-round="${r.round}" data-tick="${tick}" ${attr}>${label}</button>`;
    const buying=live!=null&&e.tick<live;
    const flat=buying?"Эпизод закупки недоступен в 2D.":tacticIndex==null?
      button(e.tick,"2D"):`<button data-tactic="${tacticIndex}">2D</button>`;
    const spatial=tacticIndex==null?
      `<button data-proof="3D" data-report-id="${esc(analysis.match_id)}" data-focus="${esc(selected)}" data-round="${r.round}" data-tick="${e.tick}">3D</button>`:
      `<button data-tactic="${tacticIndex}" data-spatial="true">3D</button>`;
    const side=["CT","T"].includes(r.player_side)?r.player_side:"";
    const facts=story.nearby?[story.nearby]:story.facts;
    const shot=e.kind==="awp_shot"||e.kind==="awp";
    const result=reviewResult(r);
    const clockLabel=buying?"Закупка":clock==="—"?"Время неизвестно":esc(clock);
    return `<section data-review-facts data-side="${side}">
      <header>
        ${side?`<span class="review-side">${side}</span>`:""}
        <strong title="Время с окончания закупки">Раунд ${r.round} · ${clockLabel}</strong>
        <div class="review-links">${flat}${spatial}<output role="status"></output></div>
      </header>
      <h3>${esc(title)}</h3>
      ${facts.map(f=>`<div class="review-event">${esc(f)}</div>`).join("")}
      ${story.meaning?`<p class="review-meaning">${esc(story.meaning)}</p>`:""}
      ${story.action?`<p class="review-action"><b>Как сыграть</b>${esc(story.action)}</p>`:""}
      <details class="review-info">
        <summary>Детали${partial?" · Запись неполная":""}<span>${knownResult(r)?esc(result.replace(/^.*? · /,"").replace("счёт после раунда ","")):""}</span></summary>
        <div>${esc(result)}</div>
        ${story.nearby?`<div>${esc(story.facts[0])}</div>`:""}
        ${stats.length?`<div>${stats.map(esc).join(" · ")}</div>`:""}
        ${context}
        <div class="review-links">${from<e.tick?button(from,"Начало · 2D","data-review-start"):""}${!buying&&end>e.tick?button(end,"Конец · 2D","data-review-end"):""}<output role="status"></output></div>
        <small>${partial?"Часть событий могла не попасть в отчёт. ":""}${analysis.timeline?.diagnostics?.skipped?"В записи есть пропуски. ":""}${stats.length?"HP относится к указанным кадрам. Прочерк означает, что нет надёжного значения. ":""}${shot?"Смещение измерено по прямой. Оно не показывает длину маршрута или попадание. ":""}Отметки на карте не доказывают видимость. Близость событий по времени не устанавливает причину.</small>
      </details>
    </section>`;
  }
  function rankedReviews() {
    const cards=analysis.local_coach?.reviews||[];
    const ranked=cards.filter(c=>Array.isArray(c?.events)&&c.events.length&&c.events.every(e=>{
      const r=reviewRound(e),k=analysis.kills?.[e?.index];
      return r&&k&&c.round===e.round&&e.source==="kills"&&Number.isInteger(e.index)&&
        k.tick===e.tick&&coachDuel(k,r,e.index)&&
        ((e.action==="kill"&&k.attacker===selected)||(e.action==="death"&&k.victim===selected));
    })).sort((a,b)=>b.events.filter(e=>e.action==="kill").length-a.events.filter(e=>e.action==="kill").length);
    return ranked;
  }
  function reviewParagraphs() {
    const ranked=rankedReviews();
    if(ranked.length){
      const picks=[ranked[0],ranked.find(c=>c!==ranked[0]&&c.quick),
        ranked.find(c=>c!==ranked[0]&&!c.quick&&c.replies?.length)].filter(Boolean);
      return picks.map(c=>{
        const [e,...rest]=c.events,k=analysis.kills[e.index],frag=e.action==="kill";
        const other=analysis.players?.[frag?k.victim:k.attacker]?.name;
        const title=[frag?"Фраг":"Гибель",other,k.weapon].filter(Boolean).join(" · ");
        const more=rest.length?`<details><summary>Другие события раунда · ${rest.length}</summary>${rest.map(x=>duelLink(analysis.kills[x.index],selected)).join("")}</details>`:"";
        const card=reviewFacts(e,reviewRound(e),title,null,more);
        if(!card&&!rest.length)return "";
        return `<section class="review-copy">${card||duelLink(k,selected)+more}</section>`;
      }).join("")||note("Недостаточно подтверждённых эпизодов для вывода.");
    }
    return note("Недостаточно подтверждённых эпизодов для вывода.");
  }
  // Closed, local projection. No report object, filenames, roster strings or IDs
  // cross this boundary. Slots are meaningful only inside this one document.
  // Project only supported decisions selected by the offline evidence checks.
  // No lesson strings, provider responses or participant identifiers cross here.
  function browserLessons(a,frames){
    if(a.local_coach.partial!==false||!Array.isArray(a.damage_events))return [];
    const lessons=[];
    for(const t of coachPicks(coachMoments())){
      const n=t.event.round,r=a.rounds[n-1];
      if(!r||r.round!==n||!knownResult(r)||r.player_side!==t.side)continue;
      let kind,loss=null,us=null,them=null;
      if(t.flash==="during"&&t.role==="partner"&&t.won===true)kind="flash";
      else if(t.role==="reply"&&t.side==="CT"&&["A","B"].includes(t.plant)&&
              !t.follow&&t.us===2&&t.them===2)kind="retake"+t.plant;
      else if(t.hitIndex!=null&&t.consecutive&&t.secondLoss&&!t.later&&
              ["hit","helped"].includes(t.role)&&t.us===t.them&&t.us>=1&&t.us<=4){
        kind=t.role==="hit"?"second":"first";
        loss=t.secondLoss;us=t.us;them=t.them;
      }else continue;
      const anchors=[t.start,t.end,...(loss===null?[]:[loss])];
      const latest=anchors.map(()=>-1),player=[];
      for(const p of frames){
        if(p[0]!==n)continue;
        anchors.forEach((tick,i)=>{
          if(p[1]>tick||p[1]<latest[i])return;
          if(p[1]>latest[i]){latest[i]=p[1];player[i]=null}
          if(p[2]===0)player[i]=p;
        });
      }
      if(anchors.every((tick,i)=>Number.isSafeInteger(tick)&&tick>=r.freeze_end_tick&&tick<=r.end_tick&&
         (!i||tick>anchors[i-1])&&latest[i]>=r.freeze_end_tick&&tick-latest[i]<=a.tick_rate/4&&
         player[i]?.[5]===(t.side==="CT"?1:2)))lessons.push([kind,n,t.start,t.end,loss,us,them]);
    }
    return lessons;
  }

  // One immutable slot per player. A snapshot at the event can still be
  // pre-kill. Require an alive/dead transition bracketing the recorded kill.
  function browserKills(a,slot,frames){
    const plan=a.local_coach;
    if(plan.partial!==false||!Array.isArray(plan.duel_indices)||!Array.isArray(plan.uncertain_rounds)||
       !Array.isArray(a.kills)||!Array.isArray(a.kill_events))return [];
    const events=[],groups=a.rounds.map(()=>new Map());
    for(const [n,t,id,,,side,alive] of frames){
      const group=groups[n-1],r=a.rounds[n-1];
      if(!group||t<r.freeze_end_tick)continue;
      if(!group.has(id))group.set(id,{side,last:-Infinity,dead:Infinity});
      const p=group.get(id);
      if(side!==p.side)p.side=0;
      if(alive===1)p.last=Math.max(t,p.last);
      if(alive===0)p.dead=Math.min(t,p.dead);
    }
    const sides={CT:1,T:2};
    for(const [i,k] of a.kills.entries()){
      const n=k?.round,r=a.rounds[n-1];
      if(!r||r.round!==n||r.time_known!==true||!(r.freeze_end_tick>r.start_tick&&r.freeze_end_tick<r.end_tick)||
         plan.uncertain_rounds.includes(n)||!Array.isArray(r.kills)||!coachDuel(k,r,i)||k.is_duel!==true)continue;
      const same=x=>x?.tick===k.tick;
      const log=a.kill_events.filter(x=>same(x)&&x.round===n&&x.phase==="round");
      const derived=r.kills.filter(same);
      const simultaneous=a.kills.filter(x=>same(x)&&x.round===n);
      // Resolve simultaneous eliminations by participant pair, never by row order.
      if(log.length!==simultaneous.length||derived.length!==simultaneous.length||
         simultaneous.filter(x=>x.victim===k.victim).length!==1||
         log.filter(x=>x.victim===k.victim).length!==1||
         !log.some(x=>!x.teamkill&&["attacker","victim","attacker_side","victim_side","is_duel"].every(key=>x[key]===k[key]))||
         !derived.some(x=>x.attacker_side===k.attacker_side&&x.victim_side===k.victim_side))continue;
      const attacker=slot.get(k.attacker),victim=slot.get(k.victim),group=groups[n-1];
      const src=group.get(attacker),dst=group.get(victim);
      if(!src?.side||!dst?.side||src.side===dst.side||src.side!==sides[k.attacker_side]||dst.side!==sides[k.victim_side]||
         (group.get(0)?.side&&group.get(0).side!==sides[r.player_side])||
         dst.last>k.tick||dst.dead<k.tick||k.tick-dst.last>a.tick_rate/4||dst.dead-k.tick>a.tick_rate/4||
         dst.last>=dst.dead||src.last>=src.dead||src.dead<=k.tick)continue;
      events.push([n,k.tick,attacker,victim]);
    }
    const seen=new Set();
    for(const [n,,,victim] of events){
      const key=n+":"+victim;
      if(seen.has(key))return [];
      seen.add(key);
    }
    return events.sort((a,b)=>a[0]-b[0]||a[1]-b[1]);
  }

  function browserCopy(){
    const a=analysis;
    if(!a||a.analysis_version!==REPORT_VERSION||selected!==a.steamid||!a.local_coach||
       !a.map_snapshots?.length||a.timeline?.unavailable||!/^de_[a-z0-9_]{2,48}$/.test(a.map_name))throw Error();
    const roster=[selected,...Object.keys(a.players).filter(id=>id!==selected)];
    const slot=new Map(roster.map((id,i)=>[id,i]));
    const players=roster.map(id=>{
      const p=a.player_stats?.[id];
      return ["rounds_played","kills","deaths","assists","adr","kast","utility_throws","utility_damage","enemies_flashed","flash_assists"]
        .map(key=>Number.isFinite(p?.[key])?p[key]:null);
    });
    const rounds=a.rounds.map(r=>[r.round,r.start_tick,
      r.time_known!==false&&r.freeze_end_tick>r.start_tick&&r.freeze_end_tick<r.end_tick?r.freeze_end_tick:null,r.end_tick,
      knownResult(r)?r.won:null,["CT","T"].includes(r.player_side)?r.player_side:null]);
    const frames=[];
    for(const p of a.map_snapshots){
      if(!slot.has(p.steamid)||!Number.isFinite(p.x)||!Number.isFinite(p.y))continue;
      frames.push([p.round,p.tick,slot.get(p.steamid),p.x,p.y,p.side==="CT"?1:p.side==="T"?2:0,
        p.is_alive===true?1:p.is_alive===false?0:null]);
    }
    const cards=[];
    function add(e,kind){
      const r=reviewRound(e);
      if(!r)return;
      const data=reviewData(e,r);
      if(!data)return;
      const {start,end,story,stats,partial}=data;
      cards.push([kind,r.round,e.tick,start,end,story.facts,story.meaning,story.action||"",stats,!!partial]);
    }
    for(const c of rankedReviews()){
      const e=c.events[0];
      add(e,e.action);
    }
    for(const e of a.observations||[]){
      if(e.kind==="awp_shot"&&reviewRound(e)&&recordedShot(e))add(e,"awp");
    }
    for(const e of a.tactical_episodes||[]){
      if(e.kind==="site")add(e,"site");
      if(e.kind==="opening"&&verifiedOpening(e)&&reviewRound(e)&&a.kills.filter((k,i)=>
        k.tick===e.tick&&k.victim===e.evidence?.victim&&k.attacker===e.evidence?.killer&&
        [k.victim,k.attacker].includes(selected)&&coachDuel(k,reviewRound(e),i)).length===1)
        add(e,e.evidence.killer===selected?"opening":"lost");
    }
    if(!frames.length)throw Error();
    const copy={map:a.map_name,rate:a.tick_rate,players,rounds,frames,cards};
    const methods=methodComparison(a);
    if(methods)copy.methods=methods.values;
    const lessons=browserLessons(a,frames);
    const events=browserKills(a,slot,frames);
    if(lessons.length||events.length){copy.lessons=lessons;copy.methods??=null}
    if(events.length)copy.events=events;
    return copy;
  }
  async function saveBrowserCopy(b){
    const current=analysis,id=selected,out=b.parentElement.querySelector("output");
    b.disabled=true;
    out.textContent="Готовим копию…";
    try{
      const copy=browserCopy(), bytes=new TextEncoder().encode(JSON.stringify(copy));
      if(bytes.length>32*1024*1024)throw Error();
      const digest=await crypto.subtle.digest("SHA-256",bytes);
      if(!b.isConnected||current!==analysis||id!==selected)return;
      const link=document.createElement("a");
      link.download="Aqviro.aqreport";
      link.href=URL.createObjectURL(new Blob([copy.events?"AQREPORT4\n":copy.lessons?"AQREPORT3\n":copy.methods?"AQREPORT2\n":"AQREPORT1\n",digest,bytes],{type:"application/octet-stream"}));
      try{link.click()}finally{setTimeout(()=>URL.revokeObjectURL(link.href),30000)}
      out.textContent="Откройте сохранённый .aqreport в браузерном отчёте.";
    }catch{
      out.textContent="Нет полной записи для экспорта или превышен лимит 32 МиБ.";
    }finally{b.disabled=false}
  }
  function profile() {
    const a = analysis,
      p = a.personal_stats || {},
      o = p.opening || {},
      series = playerRounds(a), en=q("#ti-lang").value==="en",
      u = p.situations || {};
    const maps = archive.filter((r) => r.version === REPORT_VERSION && !r.incomplete && r.steamid === selected && Number.isFinite(r.adr) && (!r.adr_status || r.adr_status==="complete")).slice(0, 8);
    return (
      grid(
        box(
          "Профиль игрока",
          statSource(a, true) + `<div class="profile-name"><svg class="profile-sight" viewBox="0 0 64 64" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="3"><path d="M32 4 56 14v20L45 51 32 60 19 51 8 34V14Z" fill="#202630"/><circle cx="32" cy="30" r="13"/><path d="M32 12v10m0 16v10M14 30h10m16 0h10"/><circle cx="32" cy="30" r="2" fill="currentColor"/></svg><div><strong>${esc(a.player_name)}</strong><small>${esc(a.role_used || "—")} · ${esc(a.map_name)}</small></div></div>` +
            playerLine(a) + metrics({"K/D":p.kd,"HS %":p.hs_pct}) +
            note("Убийства по раундам") +
            roundGraph(series,"kills",en) + sources(a),
        ),
        box(
          "Первые дуэли",
          row(ring(o.wins, o.attempts), metrics({ Побед: o.wins, Всего: o.attempts })) +
            metrics({ Смерти: p.deaths, "Без размена": u.untraded_deaths }) +
            note("Смерти по раундам") +
            roundGraph(series,"deaths",en),
        ),
      ) +
      grid(
        box(
          "Оружие · фраги",
          bars(
            arsenal(selected).filter(x=>x.k)
              .slice(0, 5)
              .map((x) => [x.name, x.k]),
          ) + go("weapons"),
        ),
        box(
          "ADR по матчам",
          bars(
            maps.map((r) => [r.map_name, historyADR(r)]),
            "blue",
          ) + go("performance"),
        ),
      ) +
      box("Что пересмотреть",
        '<div class="review-grid">'+reviewParagraphs()+'</div>'+
        '<div class="review-tools">'+go("coach")+`<div class="ti-row">${window.pywebview?
            '<a href="/" target="_blank" rel="noopener noreferrer">Открыть приложение в браузере для экспорта</a>':
            '<button data-browser-copy>Сохранить для браузера</button>'}
          <a href="/local-report/" target="_blank" rel="noopener noreferrer">Открыть отчёт в браузере</a>
          <small>Приватная копия без имён и Steam ID. Содержит статистику и позиции. Не публикуйте файл.</small>
          <output role="status"></output></div>`+'</div>')
    );
  }
  // Scopes are local to the open report and never change the underlying statistics.
  let weaponScope = "", utilityScope = "";
  function filters(label, kind, choices, current) {
    return `<div class="aq-filter" role="group" aria-label="${esc(label)}">` +
      choices.map(([key,text]) => `<button data-scope-kind="${kind}" data-choice="${esc(key)}" aria-pressed="${key===current}">${esc(text)}</button>`).join("") + "</div>";
  }
  const weaponClasses = [
    ["sniper","Снайперские",["awp","ssg08","scar20","g3sg1"]],
    ["rifle","Винтовки",["ak47","m4a1","m4a1_silencer","aug","sg556","galilar","famas"]],
    ["pistol","Пистолеты",["deagle","glock","usp_silencer","p2000","p250","tec9","cz75a","elite","fiveseven","revolver"]],
    ["smg","ПП",["mac10","mp5sd","mp7","mp9","p90","ump45","bizon"]],
  ];
  function weaponClass(name) {
    const key=normalize(name);
    return weaponClasses.find(([, ,keys])=>keys.includes(aliases[key]||key))?.[0] || "other";
  }
  function weaponView() {
    const player=analysis.players?.[selected];
    if (!player || selected!==analysis.steamid)
      return box("Оружие",note("Не удалось подтвердить игрока в этом отчёте."));
    const rows = arsenal(selected).filter(x=>!weaponScope || weaponClass(x.name)===weaponScope);
    const own = rows.filter(x=>x.k || x.shots || x.hp!=null);
    const against = rows.filter(x=>x.d).sort((a,b)=>b.d-a.d);
    const kills = own.reduce((n,x)=>n+x.k,0);
    const tabs = filters("Класс оружия","weapons", [["","Все"],...weaponClasses,["other","Другое"]],weaponScope);
    const awp = !weaponScope || weaponScope==="sniper" ? evidenceRows(["awp_shot"]) : "";
    const sources=analysis.timeline?.diagnostics?.sources;
    const gaps=[["kills","фраги и смерти"],["shot_events","выстрелы"],["damage_events","урон"]]
      .filter(([key])=>!Array.isArray(analysis[key])||!analysis[key].length||sources?.[key]?.skipped)
      .map(([,label])=>label);
    const title='<div class="aq-weapon-owner"><span>Оружие игрока</span><strong>'+
      esc(player.name||"Выбранный игрок")+'</strong><span>'+esc(analysis.map_name||"")+'</span></div>';
    const scope=weaponScope?"в этом классе":"по всему оружию";
    const leaders=own.filter(x=>x.k).slice(0,3);
    return title + tabs +
      note("Учитываются только события DEM в границах раундов. Прочерк означает отсутствие подтверждённой записи. По этим данным нельзя определить точность стрельбы.") +
      (gaps.length?note("В ленте матча есть пропуски или нет записей по категориям «"+gaps.join("», «")+"»."):"") +
      (leaders.length?grid(...leaders.map(x=>box(x.name,
        `<div class="weapon-stage">${gun(x.name)}<em>${x.k} из ${kills} фрагов ${scope}</em></div>` +
        metrics({"Записи выстрелов":x.shots||null,"Урон соперникам, HP":x.hp})))):"") +
      grid(
        box("Твои события",own.length?
          `<div class="table-wrap"><table><thead><tr><th>Оружие</th><th>Выстрелы</th><th>Фраги</th><th>Урон, HP</th></tr></thead><tbody>${own.map(x=>
            `<tr><td>${gun(x.name)} ${esc(x.name)}</td><td>${x.shots||"—"}</td><td>${x.k||"—"}</td><td>${x.hp??"—"}</td></tr>`).join("")}</tbody></table></div>` +
          note("Выстрелы и урон соперникам записаны отдельно. Урон не показывает число попаданий.") :
          note("Нет подтверждённых действий игрока в этой выборке.")),
        box("От чего ты погибал",note("Оружие соперников · число твоих смертей") +
          bars(against.map(x=>[x.name,x.d]),"blue"))
      ) +
      (awp ? box("После выстрела AWP",'<div class="review-grid">'+awp+'</div>') : "");
  }
  function awpMovement(d) {
    if(!Number.isFinite(d.distance_xy)||d.distance_xy<0||!Number.isFinite(d.elapsed)||d.elapsed<=0)
      return "Нет двух позиций для сравнения после выстрела.";
    return (d.distance_xy===0
      ? "позиция на карте совпала с исходной в пределах округления."
      : "ты был в другой точке карты.");
  }
  function recordedShot(e){
    return (analysis.shot_events||[]).filter(s=>s?.round===e.round&&s.tick===e.tick&&ownAwp(s)).length===1;
  }
  function ownAwp(s){
    return s.event==="weapon_fire"&&
      (s.fields?.steamid||s.fields?.player_steamid)===selected&&
      (!s.fields.player_steamid||s.fields.player_steamid===selected)&&
      String(s.fields.weapon).toLowerCase().replace(/^weapon_/,"")==="awp";
  }
  function evidenceRows(kinds) {
    return (analysis.observations || [])
      .filter((d) => kinds.includes(d.kind))
      .map((d) => {
        if(d.kind==="awp_shot"){
          if(d.player!=null&&d.player!==selected)return "";
          const r=reviewRound(d);
          if(!r||!recordedShot(d))return "";
          return reviewFacts(d,r,"Выстрел AWP",null,"",true);
        }
        if(!reviewRound(d)||!Array.isArray(d.grenades))return "";
        const label=d.grenades.map(g=>equipmentIcon(g)).join(" ");
        return `<div class="ti-row"><div><b>Раунд ${Number(d.round)} · ${roundTimeLabel(analysis,d.round,d.tick)}</b><p>${label}</p></div><button data-proof="2D" data-report-id="${esc(analysis.match_id)}" data-round="${d.round}" data-tick="${d.tick}">2D</button><button data-proof="3D" data-report-id="${esc(analysis.match_id)}" data-round="${d.round}" data-tick="${d.tick}">3D</button><output></output></div>`;
      })
      .join("");
  }
  const grenadeTypes = new Map([
    ["hegrenade","Осколочная"], ["smoke","Дымовая"], ["flashbang","Флешка"],
    ["flash","Флешка"], ["incendiary","Зажигательная"], ["molotov","Молотов"], ["decoy","Ложная"]
  ]);
  const grenadeLabel=k=>grenadeTypes.get(k)||"Тип неизвестен";
  function utility() {
    const player = analysis.players?.[selected];
    if (!selected || analysis.steamid !== selected || !player)
      return box("Гранаты", note("Не удалось подтвердить игрока в этом отчёте."));
    const u = analysis.personal_stats?.utility || {};
    const count = v => Number.isSafeInteger(v) && v >= 0;
    // Some parsers store 0 alongside a false availability flag.
    const known = key => u.available === true && u[key+"_known"] === true && count(u[key]) ? u[key] : null;
    const total = u.available === true && ["parser_stats","trajectories","weapon_fire"].includes(u.throws_source)
      && count(u.throws) ? u.throws : null;
    const rows = [], counts = new Map();
    let omitted = false;
    for (const [i,t] of (analysis.grenade_trajectories || []).entries()) {
      if (t?.thrower_steamid !== selected) continue;
      const r = reviewRound({player:t.thrower_steamid,round:t.round,tick:t.start_tick});
      if (!r) { omitted=true; continue; }
      const kind = grenadeTypes.has(t.type) ? t.type : "unknown";
      counts.set(kind,(counts.get(kind)||0)+1);
      const points = Array.isArray(t.points) && t.points.every(p=>Number.isFinite(p?.x)&&Number.isFinite(p?.y)) ? t.points : [];
      const live = replayLiveTick(r);
      rows.push({i,t,kind,points,playable:live==null || t.start_tick>=live});
    }
    const label = grenadeLabel;
    const visible = rows.filter(x=>!utilityScope || x.kind===utilityScope);
    const paths = visible.filter(x=>x.points.length).map(x=>x.points);
    const partial = omitted || analysis.timeline?.diagnostics?.sources?.grenade_trajectories?.skipped ||
      (total!=null && total!==rows.length);
    const entries = [...counts].sort((a,b)=>b[1]-a[1]);
    // A report can retain attributed throw totals without any replay samples.
    const summary = Object.entries(u.by_type || {});
    const aggregateOnly = !rows.length && total>0 && summary.length && summary.every(([k,n])=>grenadeTypes.has(k)&&count(n)) &&
      summary.reduce((sum,[,n])=>sum+n,0)===total;
    const title = '<div class="aq-utility-owner"><span>Гранаты за матч</span><strong>'+
      esc(player.name || "Выбранный игрок")+'</strong><span>'+esc(analysis.map_name || "")+'</span></div>';
    const events = visible.map(({i,t,kind,playable})=>{
      const time = roundTimeLabel(analysis,t.round,t.start_tick);
      const links = ["2D","3D"].map(mode=>`<button data-proof="${mode}" ${mode==="2D"?'data-throw="'+i+'"':""}
        data-report-id="${esc(analysis.match_id)}" data-focus="${esc(selected)}"
        data-round="${t.round}" data-tick="${t.start_tick}">${mode}</button>`).join("");
      return `<div><b>R${t.round} · ${time}</b><span>${label(kind)}</span>${playable?links:"До конца закупки"}<output></output></div>`;
    }).join("");
    return title + grid(
      "<div>" +
        box("Все гранаты игрока", metrics({
          "Броски":total, "Нанесено урона, HP":known("utility_damage"),
          "Флеш-ассисты":known("flash_assists"), "Ослепления соперников":known("enemies_flashed")
        }) + note("Итоги за матч не зависят от фильтра. Прочерк означает, что данных нет.")) +
        (aggregateOnly ? box("По типам · сводка игрока", bars(summary.map(([k,n])=>[label(k),n]))) :
        box("По типам · записи с моментом броска",
          bars(entries.map(([k,n])=>[label(k),n])) +
          (partial ? note("Разбивка неполная или расходится с итогом. Здесь только броски с подтверждённым игроком и временем в раунде.") : ""))) +
        box(
          "Инвентарь перед смертью",
          note("Последний живой снимок за 0,25 с до события. Возможность броска не оценивалась.") +
            (evidenceRows(["inventory"]) || note("Нет подтверждённых снимков с гранатами.")),
        ) +
        "</div>",
      box("Броски в повторе",
        (rows.length ? filters("Тип траектории","utility",[["","Все"],...entries.map(([k])=>[k,label(k)])],utilityScope) +
        note("Броски · "+visible.length+" из "+rows.length+"   /   Траектории · "+paths.length+
          "   /   Время от конца закупки") : "") +
        (paths.length ? radar(paths) : "") +
        (events ? '<div class="aq-throws">'+events+'</div>' : note("Нет подтверждённых моментов броска.")) +
        go("replay","Открыть 2D"))
    );
  }

  function patterns(clips) {
    return grid(
      ...[
        ["opening_win", "Первый фраг"],
        ["opening_loss", "Первая смерть"],
        ["trade", "Ответный фраг"],
      ].map(([kind, title]) => {
        const items = clips.map((d, i) => ({ ...d, i })).filter((d) => d.kind === kind);
        const rounds = new Set(items.map((d) => d.round));
        return box(
          title + " · " + items.length,
          note("Раундов " + rounds.size + " из " + analysis.rounds.length) +
            '<div class="pattern-rounds">' +
            items
              .map(
                (d) =>
                  `<button data-decision="${d.i}" data-side="${esc(d.side)}" title="Открыть в 2D">R${Number(d.round)} · ${esc(d.side)}${d.response_seconds != null ? " · " + Number(d.response_seconds) + " с" : ""}</button>`,
              )
              .join("") +
            "</div>",
        );
      }),
    );
  }
  function decisions() {
    const clips = analysis.decisions || [];
    if (!clips.length) return "";
    const name = (id) => esc(analysis.players?.[id]?.name || "Игрок");
    return (
      patterns(clips) +
      box(
        "Контакты · по событиям DEM",
        '<select id="decisionSide" aria-label="Сторона"><option value="">Обе стороны</option><option>CT</option><option>T</option></select>' +
          '<p>Время контакта с конца закупки. Повтор начинается чуть раньше.</p><div class="decision-list">' +
          clips
            .map((d, i) => {
              const side = analysis.rounds.find((r) => r.round === d.round)?.player_side;
              const time = roundTimeLabel(analysis,d.round,d.tick);
              return `<article data-side="${esc(side)}"><b>Раунд ${Number(d.round)} · ${time==="—"?"время неизвестно":time} · ${esc(d.title)}</b>
       <p>Факт · ${name(d.attacker)} → ${name(d.victim)} · ${esc(d.weapon)}</p>
       ${note(d.review)}<button data-decision="${i}">2D</button> <button data-film="${i}">3D</button></article>`;
            })
            .join("") +
          "</div>",
      )
    );
  }
  function postplantView() {
    const rows = analysis.postplants || [];
    if (!rows.length) return "";
    const aliveCT = rows.filter((v) => v.side === "CT" && v.alive === true);
    const aliveT = rows.filter((v) => v.side === "T" && v.alive === true);
    const stat = (list) =>
      count(list, (v) => v.won === true) + " / " + count(list, (v) => typeof v.won === "boolean");
    const headers = [
      "Раунд",
      "Плент",
      "CT : T",
      "Игрок",
      "Набор",
      "Урон через",
      "Попытки дефьюза",
      "Итог",
      "Просмотр",
    ];
    const yes = (v) => (v == null ? "—" : v ? "Да" : "Нет");
    return box(
      "После установки бомбы",
      metrics({
        Установок: rows.length,
        "CT · победы / раунды": stat(aliveCT),
        "T · победы / раунды": stat(aliveT),
      }) +
        note(
          "В сводке побед учтены только раунды с известным исходом, где игрок был жив при установке. Составы — по последнему кадру за 0,25 с. Время до первого нанесённого или полученного урона противника не показывает момент обнаружения.",
        ) +
        `<div class="table-wrap"><table id="postplants"><thead><tr>${headers.map((h) => "<th>" + h + "</th>").join("")}</tr></thead><tbody>${rows
          .map(
            (v) => `<tr>
      <td>R${Number(v.round)} · ${esc(v.side || "—")}</td><td>${esc(v.site || "—")}</td><td>${esc(v.ct ?? "—")} : ${esc(v.t ?? "—")}</td>
      <td>${v.alive == null ? "—" : v.alive ? "Жив" : "Погиб"}</td><td>${yes(v.kit)}</td><td>${v.first_damage_s == null ? "—" : Number(v.first_damage_s) + " с"}</td>
      <td>${v.side === "CT" && v.alive ? Number(v.defuse_starts) : "—"}</td><td>${v.won == null ? "—" : v.won ? "Победа" : "Поражение"}</td>
      <td>${["2D", "3D"].map((mode) => `<button data-proof="${mode}" data-report-id="${esc(analysis.match_id)}" data-round="${Number(v.round)}" data-tick="${Number(v.tick)}">${mode}</button>`).join(" ")} ${captainAllowed ? `<button data-plant="${Number(v.round)}">Сравнить</button>` : ""}<output></output></td></tr>`,
          )
          .join("")}</tbody></table></div><div id="plant-examples" aria-live="polite"></div>`,
    );
  }
  async function comparePlant(button) {
    const target = q("#plant-examples");
    const plant = analysis.postplants.find((v) => v.round === Number(button.dataset.plant));
    const box = document.createElement("div");
    target.replaceChildren(box);
    box.textContent = "Поиск по библиотеке…";
    box.scrollIntoView({ block: "nearest" });
    try {
      const result = await api("/api/pro-knowledge/similar", {
        method: "POST",
        body: {
          context: { map: analysis.map_name, match_id: analysis.match_id, postplant: plant },
          limit: 5,
        },
      });
      if (!box.isConnected) return;
      box.innerHTML =
        note("Раунд " + plant.round + " · " + (result.warning || result.method)) +
        (result.matches.length
          ? result.matches
              .map(
                ({
                  episode: e,
                }) => `<article class="evidence"><b>${esc(e.map)} · R${Number(e.round)} · ${esc(e.postplant.site)} · CT ${Number(e.postplant.ct)} / T ${Number(e.postplant.t)}</b>
      <p>${esc(e.team || "Команда не указана")} · Победитель ${esc(e.side_winner || "—")} · ${esc(e.source_file || e.match_id)}</p>
      ${(e.facts?.kill_events || [])
        .filter((k) => k.tick >= e.postplant.tick && k.tick <= e.end_tick)
        .map(
          (k) =>
            `<div>${esc(k.attacker)} → ${esc(k.victim)} · ${esc(k.weapon)}<details><summary>Диагностика</summary>Тик ${Number(k.tick)}</details></div>`,
        )
        .join("")}</article>`,
              )
              .join("")
          : note("Совпадений в других матчах нет. Для старых источников нужен повторный импорт.")) +
        go("knowledge");
      box.scrollIntoView({ block: "nearest" });
    } catch (err) {
      box.textContent = err.message;
    }
  }
  function roundTimeLabel(a, number, tick) {
    const r=a.rounds.find(x=>x.round===number),rate=a.tick_rate,live=r?.freeze_end_tick;
    if(r?.time_known===false||!Number.isFinite(tick)||!Number.isFinite(rate)||rate<=0||!Number.isSafeInteger(live)||
       !Number.isSafeInteger(r.end_tick)||live>=r.end_tick||!Number.isSafeInteger(r.start_tick)||r.start_tick<0||live<=r.start_tick||tick<r.start_tick||tick>r.end_tick)return "—";
    const freeze=tick<live, seconds=freeze?Math.ceil((live-tick)/rate):Math.floor((tick-live)/rate);
    return (freeze?"Заморозка −":"")+[Math.floor(seconds/60),seconds%60].map(v=>String(v).padStart(2,"0")).join(":");
  }
  function tacticalEvidence() {
    const episodes = (analysis.tactical_episodes || []).map((e,index)=>({...e,index}))
      .filter(e=>(e.player==null || String(e.player)===selected) && Number.isInteger(e.tick) &&
        analysis.rounds.some(r=>r.round===e.round && e.tick>=r.start_tick && e.tick<=r.end_tick));
    const equipment=new Map();
    for(const entry of analysis.item_events||[]){
      const f=entry.fields;
      if(entry.event!=="round_buy"||!f||String(f.steamid)!==String(selected)||!Number.isInteger(entry.tick))continue;
      equipment.set(entry.round, equipment.has(entry.round)?null:entry);
    }
    if (!episodes.length) return "";
    const name = id => analysis.players?.[id]?.name || "Игрок";
    const cards = episodes.map(e => {
        const i = e.index;
        const f = e.evidence || {}, c = e.context || {};
        const recorded=equipment.get(e.round);
        const snapshot=recorded && recorded.tick<=e.tick ? recorded.fields : null;
        const kit=snapshot && Array.isArray(snapshot.weapons)
          ? `<div>Снаряжение при закупке · ${roundTimeLabel(analysis,e.round,recorded.tick)} ${loadout({...snapshot,kit:snapshot.defuse_kit})}</div>`:"";
        const r=reviewRound(e);
        const duel=f.source==="kills"||["opening","support","contact"].includes(e.kind);
        const blind=e.kind==="flash"&&(analysis.blind_events||[]).some(x=>x.event==="player_blind"&&
          x.round===e.round&&x.tick===e.tick&&x.fields?.attacker_steamid===selected&&
          x.fields.victim_steamid===f.victim&&x.fields.duration===f.duration_s&&f.duration_s>0);
        const matches=duel?(analysis.kills||[]).filter((k,j)=>k.tick===e.tick&&k.attacker===f.killer&&
          k.victim===f.victim&&[k.attacker,k.victim].includes(selected)&&coachDuel(k,r,j)):[];
        if(!r||(duel&&matches.length!==1)||(e.kind==="awp"&&!recordedShot(e))||
           (e.kind==="flash"&&(!blind||f.thrower!==selected)))
          return `<article data-kind="${esc(e.kind)}"><b>Раунд ${Number(e.round)} · ${roundTimeLabel(analysis,e.round,e.tick)}</b>
            <p>Недостаточно данных для привязки эпизода к игроку и событию.</p>
            ${kit?"У выбранного игрока"+kit:""}</article>`;
        const lines = tradeLines(f);
        const trade = lines.map(line => {
          const ally = line.ally || f.nearest;
          const details = [
            line.geometry === "intersection" ? "Между позициями глаз есть поверхность" :
              line.geometry === "no_hit_partial" ? "В проверенной части карты пересечений нет" : "Геометрия неизвестна",
            line.angle_deg == null ? "Взгляд неизвестен" : "Отклонение взгляда " + line.angle_deg + "°",
            line.smoke_tick != null ? "Возможен дым с " + roundTimeLabel(analysis,e.round,line.smoke_tick) + " (радиус модели " + line.estimated_radius + " ед.)" :
              line.smoke_checked ? "Луч не пересекает оценочные зоны дыма. Видимость неизвестна" : "Данные о дыме неполны",
            line.flash === true ? "Флешка на снимке" : line.flash == null && "Состояние ослепления неизвестно",
            line.blind_tick != null && "Интервал ослепления с " + roundTimeLabel(analysis,e.round,line.blind_tick) + " охватывает смерть",
          ].filter(Boolean);
          const estimate = line.assessment === "candidate" ? "Возможен быстрый размен" :
            line.assessment === "possible_constraint" ? "Возможны помехи размену" : "Возможность размена неизвестна";
          return `<p><b>${esc(name(ally))}</b> → убийца · ${esc(details.join(" / "))}<br>Гипотеза · ${estimate}.</p>`;
        }).join("");
        const facts = [
          (e.participants||[]).map(name).join(" · "), c.weapon, c.own_buy && "Закупка " + c.own_buy,
          c.money != null && "$" + c.money,
          f.own_alive != null && f.enemy_alive != null && "До события · " + f.own_alive + " против " + f.enemy_alive,
          f.versus != null && "После события · 1 против "+f.versus,
          e.kind==="flash" && blind && "Ослеплён " + name(f.victim),
          Number.isFinite(f.angle_deg) && "Угол между отметками · "+f.angle_deg+"°",
          Number.isFinite(f.near_allies)&&Number.isFinite(f.near_enemies) &&
            "У точки установки · своих "+f.near_allies+", соперников "+f.near_enemies,
          f.trader && f.trade_tick>e.tick && (analysis.kills||[]).some(k=>k.round===e.round&&
            k.tick===f.trade_tick&&k.attacker===f.trader&&k.victim===f.killer) &&
            "Разменял " + name(f.trader) + " · " + roundTimeLabel(analysis,e.round,f.trade_tick),
          f.kill_tick!=null && f.kill_tick>=e.tick && (analysis.kills||[]).some(k=>k.round===e.round&&
            k.tick===f.kill_tick&&k.victim===f.victim) && "Гибель цели · "+roundTimeLabel(analysis,e.round,f.kill_tick),
          e.kind==="recontact"&&Number.isFinite(f.displacement)&&"Между отметками · "+f.displacement+" ед. по прямой",
          f.nearest && "Ближайший союзник · " + name(f.nearest),
          f.spotted != null && (f.spotted ? "Соперник отмечен" : "Нет отметки в этот момент"),
          c.flash_active && "Действовала флешка", f.through_smoke && "Через дым по DEM",
          f.grenades?.join(", "), f.site && "Плент " + f.site,

        ].filter(Boolean);
        const sameTick=e.kind==="opening"&&(analysis.kills||[]).some(k=>k.round===e.round&&k.tick===e.tick&&k.victim!==f.victim);
        const opening=verifiedOpening(e);
        const title=sameTick?"Одновременные фраги":opening?(f.killer===selected?"Ты открыл раунд":"Ты погиб первым"):duel?(f.killer===selected?"Твой фраг":"Твоя гибель")+(c.weapon?" · "+c.weapon:""):e.title;
        const context=`${facts.length?`<p>${esc(facts.join(" / "))}</p>`:""}${kit}
          ${trade ? `<details><summary>Линии размена · ${lines.length} · ${roundTimeLabel(analysis,e.round,f.sample_tick)}</summary>
          ${trade}<p>Проверен отрезок между глазами на снимке до фрага. Траектория пули, видимость и безопасность выхода не подтверждены.</p></details>` : ""}
        `;
        const card=reviewFacts(e,r,title,i,context);
        return card?`<article data-kind="${esc(e.kind)}">${card}</article>`:"";
      });
    const visible=episodes.filter((_,i)=>cards[i]);
    if(!visible.length)return "";
    const names = new Map(), totals = new Map();
    for (const e of visible) {
      names.set(e.kind, e.kind === "flash" ? "Флешки" : e.title);
      totals.set(e.kind, (totals.get(e.kind) || 0) + 1);
    }
    return box("Тактические эпизоды",
      '<select id="ti-kind" aria-label="Тип эпизода"><option value="">Все эпизоды · ' +
      visible.length + '</option>' + Array.from(names, ([key, title]) =>
        `<option value="${esc(key)}">${esc(title)} · ${totals.get(key)}</option>`).join("") + '</select>' +
      '<div class="decision-list review-grid" id="ti-evidence">' + cards.join("") + '</div>');
  }
  function renderMapState(report, text) {
    if (analysis !== report || active !== "tactical") return;
    const label = q("#ti-map-health");
    if (!label) return;
    label.textContent = text;
    q("#ti-refresh-tactics").disabled = mapTask?.report === report && mapTask.refresh;
  }

  function tradeLines(f) {
    return [f?.trade_line, ...(f?.other_trade_lines || [])].filter(Boolean);
  }

  function mapSummary(report, key) {
    const lines = (report.tactical_episodes || []).flatMap(e => tradeLines(e.evidence));
    const saved = report.tactical_map_key || lines.find(l => l.export)?.export;
    if (saved && saved !== key) return "Карта готова. Отчёт использует прежний экспорт. Обновите анализ.";
    if (lines.some(line => !line.ally)) return "В старом отчёте проверен только ближайший союзник. Обновите тактический анализ для проверки остальных.";
    if (!saved) return "Карта готова. Обновите анализ для проверки по актуальной геометрии.";
    const count = state => lines.filter(l => l.geometry === state).length;
    return "Карта готова · " + key + " · Пересечения " + count("intersection") +
      " · Без пересечений в проверенной части " + count("no_hit_partial") +
      " · Геометрия неизвестна " + count("unknown") +
      (lines.length ? "" : " · Нет подходящих линий размена");
  }

  // Two serialized map workers at 1800 s each, plus five minutes of margin.
  // This limits UI waiting only. A submitted export or refresh can still finish.
  const mapWaitMs = 65 * 60_000, pollMs = 5000;
  const uncertainRefresh = new WeakSet();
  const serverNotice = "Сервер может завершить пересчёт и сохранить результат. Для проверки откройте отчёт заново из истории.";
  let mapTask;

  async function mapStep(task, ms, send, readOnly = false) {
    const controller = readOnly ? new AbortController() : null;
    let timer;
    const timeout = new Promise((resolve, reject) => {
      task.stop = () => {
        clearTimeout(timer);
        reject(new Error("Время ожидания истекло. Повторите вручную."));
        controller?.abort();
      };
      timer = setTimeout(send ? task.stop : resolve, ms);
    });
    try {
      return await (send ? Promise.race([timeout, send(controller?.signal)]) : timeout);
    } finally {
      clearTimeout(timer);
      task.stop = null;
    }
  }

  async function tacticalMap(report, refresh = false) {
    const button = q("#ti-refresh-tactics");
    if (!button || analysis !== report || active !== "tactical") return;
    if (mapTask?.report === report && mapTask.refresh && mapTask.intent === reportIntent.signal)
      return renderMapState(report, mapTask.text);
    mapTask?.cancel();
    if (!Array.isArray(report.smoke_effects) ||
        !report.map_snapshots?.some(f => f.steamid === report.steamid && f.eye && f.view_recorded)) {
      button.disabled = true;
      q("#ti-map-health").textContent = "Недостаточно сохранённой телеметрии. Повторно импортируйте DEM.";
      return;
    }
    const intent = reportIntent.signal;
    const task = {report, refresh, intent, cancel};
    mapTask = task;
    const current = () => mapTask === task && !intent.aborted && analysis === report && active === "tactical";
    function cancel() {
      intent.removeEventListener("abort", cancel);
      if (mapTask !== task) return;
      mapTask = null;
      task.stop?.();
      renderMapState(report, uncertainRefresh.has(report) ? serverNotice : "Проверка остановлена. Повторите вручную.");
    }
    intent.addEventListener("abort", cancel, {once:true});
    const say = text => {
      task.text = text + (uncertainRefresh.has(report) ? " " + serverNotice : "");
      renderMapState(report, task.text);
    };
    const deadline = performance.now() + mapWaitMs;
    const remaining = () => {
      const left = deadline - performance.now();
      if (left <= 0) throw Error("Ожидание карты завершено. Проверьте статус повторно.");
      return left;
    };
    const map = status => mapStep(task, Math.min(30_000, remaining()), signal =>
      api("/api/3d-viewer/map" + (status ? "?status_only=true" : ""),
        {method:"POST", body:{map_name:report.map_name}, signal}), status);
    try {
      say(refresh ? "Подготовка карты…" : "Проверка карты…");
      let state = await map(!refresh);
      if (!current()) return;
      if (!refresh) {
        say(state.status === "ready" ? mapSummary(report, state.cache_key) :
          state.status === "preparing" ? "Карта готовится. Для продолжения нажмите «Обновить»." :
          "Карта не готова. Для подготовки нажмите «Обновить».");
        return;
      }
      for (let i=0; state.status === "preparing"; i++) {
        if (i >= mapWaitMs / pollMs) throw Error("Лимит проверок карты исчерпан. Повторите вручную.");
        await mapStep(task, Math.min(pollMs, remaining()));
        if (!current()) return;
        state = await map(true);
        if (!current()) return;
      }
      remaining();
      if (state.status !== "ready" || !state.cache_key) throw Error(state.error || "Не удалось подготовить карту.");
      const path = [report.match_id, report.steamid].map(encodeURIComponent).join("/");
      if (!current()) return;
      uncertainRefresh.add(report);
      say("Пересчёт по сохранённой телеметрии…");
      const update = await mapStep(task, 120_000, () =>
        api("/api/analyses/" + path + "/tactics?cache_key=" + encodeURIComponent(state.cache_key), {method:"POST"}));
      if (!current()) return;
      if (update.tactical_map_key !== state.cache_key || !Array.isArray(update.tactical_episodes))
        throw Error("Ответ не соответствует карте.");
      uncertainRefresh.delete(report);
      Object.assign(report, update);
      slot("tactical").innerHTML = tactics();
      say("Обновлено · " + mapSummary(report, state.cache_key));
    } catch (error) {
      if (current()) say(error.message || "Ошибка проверки карты.");
    } finally {
      intent.removeEventListener("abort", cancel);
      if (mapTask === task) {
        mapTask = null;
        renderMapState(report, task.text);
      }
    }
  }

  // Keep the entire earliest tick. Two kills in one server tick have no known ordering.
  function duelEvents(rounds) {
    const byRound = new Map(), first = new Map();
    for (const r of rounds) byRound.set(r.round, byRound.has(r.round) ? null : r);
    const kills = (analysis.kills || []).filter((k,i) => k && coachDuel(k, byRound.get(k.round),i) &&
      ["T","CT"].includes(k.attacker_side) && ["T","CT"].includes(k.victim_side))
      .sort((a,b)=>a.tick-b.tick);
    for (const k of kills) if (!first.has(k.round)&&!analysis.local_coach?.uncertain_rounds?.includes(k.round)) first.set(k.round,k.tick);
    return {kills, openings:kills.filter(k=>first.get(k.round)===k.tick)};
  }
  function duelLink(k, id) {
    const opponent = String(k.attacker)===id ? k.victim : k.attacker;
    return `<div class="aq-duel"><span>R${Number(k.round)} · ${String(k.attacker)===id?"Фраг":"Гибель"} · ${esc(analysis.players?.[opponent]?.name || "соперник")} · ${esc(k.weapon || "—")} · ${roundTimeLabel(analysis,k.round,k.tick)}</span>` +
      ["2D","3D"].map(mode=>`<button data-proof="${mode}" data-focus="${esc(id)}" data-report-id="${esc(analysis.match_id)}" data-round="${Number(k.round)}" data-tick="${Number(k.tick)}">${mode}</button>`).join("") +
      "<output></output></div>";
  }
  function tacticalSummary() {
    const panels = ["T","CT"].map(side=>{
      const rounds=analysis.rounds.filter(r=>r.player_side===side);
      const scored=rounds.filter(r=>typeof r.won==="boolean");
      const wins=count(scored,r=>r.won);
      const own=duelEvents(rounds).openings.filter(k=>[k.attacker,k.victim].map(String).includes(selected));
      const trades=(analysis.decisions||[]).filter(d=>d.kind==="trade" && String(d.player)===selected &&
        rounds.some(r=>r.round===d.round && d.tick>=r.start_tick && d.tick<=r.end_tick));
      const post=(analysis.postplants||[]).filter(d=>d.side===side && d.alive && d.player===selected);
      const afterPlant=scored.filter(r=>post.some(d=>d.round===r.round));
      const clutch=analysis.personal_stats?.situations?.clutch_round_numbers;
      const inClutch=scored.filter(r=>Array.isArray(clutch)&&clutch.includes(r.round));
      const ratio=rs=>rs.length?count(rs,r=>r.won)+" / "+rs.length:"—";
      return box(side+" · доля побед",
        row(ring(wins,scored.length,side==="T"?"orange":"blue"),
          metrics({"Победы":scored.length?wins:null,"С исходом":scored.length,"Раунды":rounds.length}))+
        (rounds.length ? strip(rounds,true) +
          metrics({"Размены":Array.isArray(analysis.decisions)?trades.length:null,
            "1vX · победы":ratio(inClutch),[side==="CT"?"Ретейк¹":"Защита¹"]:ratio(afterPlant)})+
          (own.length ? `<details><summary>Первые дуэли · ${count(own,k=>String(k.attacker)===selected)} фрагов из ${own.length}</summary>${own.map(k=>duelLink(k,selected)).join("")}</details>` :
            note("Нет подтверждённых первых дуэлей")) : note("Нет раундов за эту сторону")));
    });
    const groups=new Map();
    for (const e of analysis.tactical_episodes||[]) {
      if (!Number.isInteger(e.tick) || String(e.player)!==selected || !analysis.rounds.some(r=>r.round===e.round && e.tick>=r.start_tick && e.tick<=r.end_tick)) continue;
      if (!groups.has(e.kind)) groups.set(e.kind,{title:e.title,rounds:new Set()});
      groups.get(e.kind).rounds.add(e.round);
    }
    const patterns=[...groups].filter(([,g])=>g.rounds.size>1).sort((a,b)=>b[1].rounds.size-a[1].rounds.size);
    panels.push(box("Повторяющиеся ситуации",patterns.length ? patterns.slice(0,5).map(([kind,g])=>
      `<button class="aq-pattern" data-pattern="${esc(kind)}"><span>${esc(g.title)}</span><b>${g.rounds.size} р.</b><i style="width:${pct(g.rounds.size,analysis.rounds.length)}%"></i></button>`).join("")+
      note("Разные раунды одного матча. Повтор ситуации сам по себе не доказывает ошибку.") : note("Нет эпизодов одного типа в разных раундах.")));
    return '<div class="aq-side">'+panels.join("")+'</div>'+
      note("¹ Победы из раундов с известным исходом, где игрок был жив при установке. Участие в ретейке не установлено. Если первые фраги произошли одновременно, учитываются все. Тире означает, что данных или случаев нет.");
  }
  function tactics() {
    const p = analysis.personal_stats || {},
      u = p.situations || {};
    return (
      timelineWarning(analysis) +
      box("Карта и размены", '<div class="ti-row"><output id="ti-map-health" aria-live="polite"></output>' +
        '<button id="ti-refresh-tactics">Обновить тактический анализ</button></div>') +
      tacticalSummary() +
      row(metrics({ Размены: u.trade_kills, Клатчи: u.clutch_rounds, "Победы 1vX": u.clutch_wins }),
        go("episodes"), captainAllowed ? '<button data-captain-context>База знаний по карте</button>' : "") +
      tacticalEvidence() +
      postplantView() +
      decisions()
    );
  }
  const roleNames = {
    awper: "AWPer",
    rifler: "Rifler",
    entry: "Entry",
    support: "Support",
    lurker: "Lurker",
    igl: "IGL",
    anchor: "Anchor",
    rotator: "Rotator",
  };
  const roleKey = () => "vod-roles-" + episodeKey();
  function savedRoles() {
    try {
      const data = JSON.parse(localStorage.getItem(roleKey()) || "{}");
      return Object.fromEntries(
        Object.entries(data).filter(([k, v]) => /^(CT|T|[RW]\d+)$/.test(k) && Object.hasOwn(roleNames, v)),
      );
    } catch {
      return {};
    }
  }
  function roundRoles() {
    const choices = savedRoles(),
      result = {};
    for (const rd of analysis.rounds) {
      const value = choices["R" + rd.round] || choices[rd.player_side];
      if (value && !["awper","rifler"].includes(value)) result[rd.round] = value;
    }
    return result;
  }
  function weaponRoles() {
    const choices=savedRoles(),result={};
    for(const rd of analysis.rounds){
      const value=choices["W"+rd.round]||choices["R"+rd.round]||choices[rd.player_side];
      if(["awper","rifler"].includes(value))result[rd.round]=value;
    }
    return result;
  }
  function roundFacts(n) {
    const {weapon,position}=analysis.local_coach?.rounds?.[n]||{};
    const time=t=>roundTimeLabel(analysis,n,t);
    const gun=weapon?`${weapon.name==="awp"?"AWP":"Винтовка"} · выстрел ${weapon.name} в ${time(weapon.tick)}`:"Оружие роли неизвестно";
    const place=position?`Возможна ротация CT. Сравни позиции после установки (${time(position.start)}–${time(position.end)}).`:"Позиционная функция неизвестна";
    return note(gun)+note(place);
  }
  function roleControls() {
    const choices=savedRoles(),weapons=weaponRoles();
    const control=(scope,label,inherited,gun=false)=>
      `<label>${esc(label)} <select data-assignment="${esc(scope)}"><option value="">${esc(roleNames[inherited]||"Авто")}</option>${Object.entries(roleNames)
        .filter(([v])=>["awper","rifler"].includes(v)===gun)
        .map(([v,name])=>`<option value="${v}" ${(gun?weapons[scope.slice(1)]:choices[scope])===v?"selected":""}>${name}</option>`).join("")}</select></label>`;
    return box("Роли по раундам",
      note("Оружие и позиция независимы. Выстрел подтверждает использование оружия. Перемещение даёт только гипотезу. Ручные поправки сохраняются локально.")+
      `<details id="round-roles" class="trend-proof"><summary>Основания и поправки · ${analysis.rounds.length} раундов</summary>`+
      row(...["CT","T"].map(side=>control(side,"Позиция · "+side)))+
      '<div class="role-grid">'+analysis.rounds.map(rd=>
        `<section class="evidence"><b>R${rd.round} · ${esc(rd.player_side||"—")}</b>${roundFacts(rd.round)}
        ${control("W"+rd.round,"Оружие",null,true)}${control("R"+rd.round,"Функция",choices[rd.player_side])}</section>`).join("")+"</div></details>");
  }
  // Bind a pick to the selected participant and exact source row, including simultaneous events.
  function coachEvent(step, legacy=false) {
    // Older reports can identify the participant in kills even without a display roster.
    const rd=reviewRound(step,false);
    if(!rd||step.source!=="kills"||!Number.isSafeInteger(step.index)||step.index<0)return null;
    const k=analysis.kills?.[step.index];
    if(!coachDuel(k,rd,step.index)||k.tick!==step.tick)return null;
    const action=String(k.attacker)===selected?"kill":String(k.victim)===selected?"death":null;
    if(!action||(step.action!==action&&!(legacy&&step.action===undefined)))return null;
    const side=action==="kill"?k.attacker_side:k.victim_side;
    if(["CT","T"].includes(rd.player_side)&&["CT","T"].includes(side)&&side!==rd.player_side)return null;
    return {source:"kills",index:step.index,player:selected,round:rd.round,tick:k.tick,action};
  }
  function verifiedStep(i) {
    return coachEvent(analysis.local_coach?.steps?.[i]);
  }
  // A trade here is an observed reply, never a claim about a possible peek.
  // Use the native window and flags. Display names in rounds.kills are not IDs.
  function tradeRoster(frames,n,t,roster) {
    const group=frames.filter(p=>p.tick===t&&p.round===n);
    if(group.length!==roster.length)return null;
    const byId=new Map(group.map(p=>[p.steamid,p]));
    if(byId.size!==roster.length||!roster.every(id=>byId.has(id)))return null;
    for(const p of group){
      if(!["CT","T"].includes(p.side)||typeof p.is_alive!=="boolean")return null;
      if(p.health!=null&&(!Number.isInteger(p.health)||p.health<0||p.health>100||(p.health>0)!==p.is_alive))return null;
    }
    return byId;
  }
  function rosterSampler(r,rows,frames,roster,rate) {
    const n=r.round;
    return (tick,before)=>{
      let time=null;
      for(const p of frames){
        const t=p.tick;
        if(!Number.isSafeInteger(t)||p.round!==n||t<r.freeze_end_tick||t>r.end_tick||
           (t<tick)!==before||Math.abs(t-tick)>rate/4)continue;
        if(time===null||Math.abs(t-tick)<Math.abs(time-tick))time=t;
      }
      if(time===null)return;
      const group=tradeRoster(frames,n,time,roster);
      if(!group)return;
      const deaths=rows.filter(({k})=>k.tick<=time);
      const dead=new Set(deaths.map(({k})=>k.victim));
      if(dead.size!==deaths.length||deaths.some(({k})=>group.get(k.victim)?.side!==k.victim_side)||
         !roster.every(id=>group.get(id).is_alive===!dead.has(id)))return;
      return group;
    };
  }

  function gunHit(d) {
    const f=d.fields;
    return d.event==="player_hurt"&&(d.phase==null||d.phase==="round")&&Number.isSafeInteger(d.tick)&&
      typeof f?.weapon==="string"&&weaponClass(f.weapon)!=="other"&&
      [f.health_before,f.health_after,f.dmg_health_taken].every(Number.isInteger)&&
      f.health_before<=100&&f.health_after>=0&&f.dmg_health_taken>0&&
      f.health_before-f.health_after===f.dmg_health_taken&&f.dmg_health===f.dmg_health_taken;
  }

  // EndTick is calculated from the duration. Require the sampled effect too.
  // We can establish timing and damage, not what a player saw or intended.
  function flashPlays(r,rows,damage,confirmed,sample,rate) {
    if(!Array.isArray(analysis.blind_events))return [];
    const round=r.round,side=r.player_side,plays=[];
    const effects=analysis.blind_events.filter(b=>b?.round===round);
    const valid=b=>b.event==="player_blind"&&(b.phase==null||b.phase==="round")&&Number.isSafeInteger(b.tick)&&Number.isSafeInteger(b.end_tick)&&
      b.tick>=r.freeze_end_tick&&b.end_tick>b.tick&&Number.isFinite(b.fields?.duration)&&
      b.end_tick-b.tick===Math.round(b.fields.duration*rate);
    for(const b of effects){
      if(!valid(b))continue;
      const {attacker_steamid:thrower,victim_steamid:enemy}=b.fields,start=b.tick;
      const involving=({d})=>d.fields?.victim_steamid===enemy||d.fields?.attacker_steamid===enemy;
      const exchange=damage.filter(x=>involving(x)&&x.d.tick>=start&&x.d.tick<b.end_tick);
      const hit=exchange[0]?.d;
      if(!hit||hit.tick===start||!gunHit(hit))continue;
      const mate=hit.fields.attacker_steamid===enemy?hit.fields.victim_steamid:hit.fields.attacker_steamid;
      if(![thrower,mate].includes(selected)||new Set([thrower,mate,enemy]).size!==3)continue;
      // The next death must settle this pair's duel. Never pick a convenient
      // later kill after an intervening fight or order two deaths on a tick.
      const next=rows.find(({k})=>k.tick>=start);
      if(!next||!confirmed(next.k,next.index))continue;
      const {k,index}=next,won=k.victim===enemy,end=k.tick;
      if(end<hit.tick||end>=b.end_tick||k.attacker!==(won?mate:enemy)||k.victim!==(won?enemy:mate))continue;
      const event={source:"blind_events",round,player:selected,tick:start,side};
      if(!reviewRound(event)||analysis.kill_events.some(e=>e?.tick>=start&&e.tick<=end&&
         (e.round!==round||e.phase!=="round")))continue;
      const pre=sample(start,true),contact=sample(hit.tick,true),finish=sample(end,true);
      if(!pre||!contact||!finish||contact.get(enemy)?.tick<start||
         ![thrower,mate,enemy].every(id=>pre.get(id)?.is_alive&&contact.get(id)?.is_alive&&finish.get(id)?.is_alive&&
           pre.get(id).side===contact.get(id).side&&pre.get(id).side===finish.get(id).side)||
         pre.get(thrower).side!==side||pre.get(mate).side!==side||pre.get(enemy).side===side||
         pre.get(k.attacker).side!==k.attacker_side||pre.get(k.victim).side!==k.victim_side)continue;
      const pair=d=>[d.fields?.attacker_steamid,d.fields?.victim_steamid].includes(mate)&&
        gunHit(d)&&pre.get(d.fields.attacker_steamid)?.side===d.fields.attacker_side&&
        pre.get(d.fields.victim_steamid)?.side===d.fields.victim_side;
      const duel=exchange.filter(x=>x.d.tick<=end);
      const last=duel.at(-1).d;
      if(duel.some(({d},i)=>!pair(d)||(i&&duel[i-1].d.tick===d.tick))||
         last.tick!==end||last.fields.victim_steamid!==k.victim||last.fields.health_after!==0||
         contact.get(hit.fields.victim_steamid).health!==hit.fields.health_before)continue;
      // A second flash on either participant makes attribution ambiguous.
      const overlaps=id=>effects.filter(x=>x.fields?.victim_steamid===id&&
        (!valid(x)||x.tick<=end&&x.end_tick>=start));
      const own=overlaps(mate),ally=own[0];
      if(overlaps(enemy).length!==1||own.length>1||ally&&(!valid(ally)||ally.tick!==start||
         ally.fields.attacker_steamid!==thrower||[hit.tick,end].includes(ally.end_tick)))continue;
      const both=!!ally&&ally.end_tick>hit.tick;
      if(![contact,finish].every(group=>group.get(enemy).flash_active===true&&
         group.get(mate).flash_active===(!!ally&&group.get(mate).tick<ally.end_tick))||
         contact.get(mate).flash_active!==both||k.attackerblind!==(won?!!ally&&end<ally.end_tick:true))continue;

      // Only a recorded preceding hit can show that damage came before support.
      const prior=damage.filter(x=>involving(x)&&x.d.tick<start&&x.d.tick>=start-rate&&
        [x.d.fields.attacker_steamid,x.d.fields.victim_steamid].includes(mate));
      const earlier=prior.at(-1)?.d;
      if(earlier&&(!pair(earlier)||earlier.fields.health_after===0||prior.at(-2)?.d.tick===earlier.tick||
         earlier.tick<r.freeze_end_tick||rows.some(({k})=>k.tick>=earlier.tick&&k.tick<start)))continue;
      const timing=both?"both":earlier?earlier.fields.victim_steamid===mate?"hurt":"ahead":ally?"recovered":"during";
      plays.push({event,role:thrower===selected?"thrower":"partner",side,start,end,kill:index,
        flash:timing,won,hit:hit.tick,hitEnemy:hit.fields.victim_steamid===enemy,hp:hit.fields.health_before,
        prior:earlier?.tick,priorHP:earlier?.fields.health_after,priorBefore:earlier?.fields.health_before,
        participants:[thrower,mate,enemy]});
    }
    return plays;
  }

  // A player_hurt row identifies both participants. weapon_fire has no target.
  // Require an intact window and a living attacker at its end, not just a
  // missing kill row. The HP change describes this hit, not the whole fight.
  function tradeContact(r,rows,first,damage,sample,roster,windowTicks) {
    const {k:death,index}=first,n=r.round,side=r.player_side;
    const start=death.tick,until=start+windowTicks,enemy=death.attacker;
    if(death.victim_side!==side||until>=r.end_tick||
       rows.some(({k})=>k.tick>start&&k.tick<=until&&k.victim===enemy)||
       analysis.kill_events.some(k=>k?.tick>=start&&k.tick<=until&&(k.round!==n||k.phase!=="round")))return;
    const hits=damage.filter(({d})=>d.tick>start&&d.tick<=until&&d.fields?.victim_steamid===enemy);
    if(!hits.length)return;
    const {d,index:hitIndex}=hits[0],f=d.fields,shooter=f.attacker_steamid,end=d.tick;
    const role=shooter===selected?"hit":death.victim===selected?"helped":null;
    if(!role||!roster.includes(shooter)||shooter===death.victim||shooter===enemy||
       !Number.isSafeInteger(end)||d.event!=="player_hurt"||(d.phase!=null&&d.phase!=="round")||
       f.attacker_side!==side||f.victim_side!==death.attacker_side||
       typeof f.weapon!=="string"||weaponClass(f.weapon)==="other"||
       hits.some(({d:x},i)=>x.fields.attacker_steamid!==shooter||(i>0&&x.tick===end))||
       rows.some(({k})=>k.tick>start&&k.tick<=end))return;
    const {health_before:hp,health_after:left,dmg_health_taken:loss}=f;
    if(![hp,left,loss].every(Number.isInteger)||hp>100||left<=0||hp<=left||
       hp-left!==loss||f.dmg_health!==loss)return;
    const event=role==="hit"?{source:"damage_events",player:selected,round:n,index:hitIndex,tick:end,side}:
      coachEvent({source:"kills",player:selected,round:n,index,tick:start,action:"death"});
    if(!reviewRound(event))return;

    const pre=sample(start,true),before=sample(end,true),after=sample(end,false),last=sample(until,false);
    if(!pre||!before||!after||!last||pre.get(enemy).side!==death.attacker_side||
       pre.get(death.victim).side!==side||pre.get(shooter).side!==side||
       ![before,after,last].every(group=>roster.every(id=>group.get(id).side===pre.get(id).side))||
       !pre.get(death.victim).is_alive||after.get(death.victim).is_alive||
       !before.get(shooter).is_alive||!after.get(shooter).is_alive||
       rows.some(({k})=>k.tick>end&&k.tick<=after.get(shooter).tick)||
       before.get(enemy).health!==hp||after.get(enemy).health!==left||!last.get(enemy).is_alive)return;
    const alive=roster.filter(id=>after.get(id).is_alive);
    const us=alive.filter(id=>after.get(id).side===side).length;
    return {event,role,side,us,them:alive.length-us,first:index,hitIndex,start,end,hp,left,weapon:f.weapon,
      participants:[enemy,death.victim,shooter]};
  }
  // Follow a favourable exchange only to the next loss. A roster advantage
  // alone says nothing about whether a second player was already involved.
  function afterTrade(t,rows,i,post,confirmed,sample,damage,rate,windowTicks) {
    const {side,us,them,plant,role,end}=t;
    if(role!=="reply"||us<=them||!Array.isArray(analysis.bomb_events))return;
    const last=them===1&&!plant;
    if(!last&&!(plant&&side==="T"&&them>1))return;
    const next=rows[i+1],answer=rows[i+2];
    if(!next||!confirmed(next.k,next.index,last?"traded":null))return;
    const {tick:loss,attacker:killer,victim}=next.k;
    const other=side==="CT"?"T":"CT";
    if(loss<=end||next.k.victim_side!==side||next.k.attacker_side!==other||
       post.get(killer)?.side!==other||!post.get(killer).is_alive||!post.get(victim)?.is_alive)return;
    const until=last?answer?.k.tick:loss;
    if(!until||analysis.kill_events.some(k=>k?.tick>=end&&k.tick<=until&&
       (k.round!==t.event.round||k.phase!=="round")))return;
    if(analysis.bomb_events.some(b=>b?.round===t.event.round&&
       (!Number.isSafeInteger(b.tick)||(b.tick>=end&&b.tick<=until)||(!plant&&b.event_type==="planted"&&b.tick<end))))return;
    const stable=group=>group&&[...post].every(([id,p])=>group.get(id).side===p.side);
    const before=sample(loss,true),after=sample(loss,false);
    if(!stable(before)||!stable(after)||!before.get(victim).is_alive||after.get(victim).is_alive||
       !after.get(killer).is_alive||(answer&&after.get(killer).tick>=answer.k.tick))return;
    const result={loss,killer,victim};
    if(last){
      if(rows[i+3]||until<=loss||until-loss>windowTicks||!confirmed(answer.k,answer.index,"trade_kill")||
         answer.k.victim!==killer||answer.k.victim_side!==other||answer.k.attacker_side!==side)return;
      const mate=answer.k.attacker,finish=sample(until,false);
      if(!stable(finish)||!after.get(mate)?.is_alive||after.get(mate).side!==side||
         !finish.get(mate).is_alive||finish.get(killer).is_alive)return;
      result.mate=mate;
      result.finish=until;
      if(mate===selected)return {...result,kind:"twice"};
    }
    if(victim!==selected)return;

    // Use the same one-second contact interval as the flash review. For a
    // shared duel require the finisher to hit first and the player to follow.
    const contact=damage.filter(({d})=>d.tick>end&&d.tick>=loss-rate&&d.tick<loss);
    const hit=contact.filter(({d})=>d.fields?.attacker_steamid===selected).at(-1)?.d;
    const target=hit?.fields.victim_steamid;
    if(!hit||(target===killer)!==last||!after.get(target)?.is_alive||after.get(target).side!==other)return;
    const hits=contact.filter(({d})=>d.fields?.victim_steamid===target);
    const first=hits[0].d;
    if(hits.at(-1).d!==hit||damage.some(({d})=>d.tick===loss&&d.fields?.victim_steamid===target)||
       contact.some(({d})=>d!==hit&&d.tick===hit.tick&&d.fields?.attacker_steamid===selected))return;
    if(hits.some(({d},j)=>{
      const f=d.fields,prev=hits[j-1]?.d;
      return !gunHit(d)||f.attacker_side!==side||f.victim_side!==other||
        f.attacker_steamid!==(last&&!j?result.mate:selected)||
        prev&&(prev.tick===d.tick||prev.fields.health_after!==f.health_before);
    }))return;
    const initial=sample(first.tick,true),left=hit.fields.health_after;
    if(!stable(initial)||initial.get(target).tick<end||!initial.get(selected).is_alive||
       initial.get(target).health!==first.fields.health_before||after.get(target).health!==left)return;
    if(last)return {...result,kind:"together",support:first.tick,hit:hit.tick,target,left};
    const hp=post.get(selected).health;
    if(!Number.isInteger(hp)||hp!==before.get(selected).health)return;
    const partner=[...post.values()].filter(p=>p.side===side&&p.is_alive&&Number.isInteger(p.health)&&
      p.health>hp&&before.get(p.steamid).health===p.health).sort((a,b)=>b.health-a.health)[0];
    if(!partner)return;
    return {...result,kind:"split",hit:hit.tick,target,left,hp,partner:partner.steamid,partnerHP:partner.health};
  }

  // Compare the same player's opening deaths on one side. Reconcile the killer's HP
  // through the entire window before counting a lack of recorded damage.
  function openingLoss(r,rows,damage,confirmed,sample,roster,windowTicks) {
    const first=rows[0],a=first?.k,side=r.player_side,n=r.round;
    if(!analysis.match_id||roster.length!==10||a?.victim!==selected||a.victim_side!==side||
       !confirmed(a,first.index)||!Array.isArray(analysis.bomb_events))return;
    const start=a.tick,until=start+windowTicks,enemy=a.attacker;
    const event=coachEvent({source:"kills",round:n,player:selected,tick:start,index:first.index,action:"death"});
    if(!event||until>=r.end_tick||analysis.bomb_events.some(b=>!Number.isSafeInteger(b?.round)||b.round===n&&
       (!Number.isSafeInteger(b.tick)||b.tick<=until&&!["plant_begin","plant_aborted"].includes(b.event_type)))||
       analysis.kill_events.some(k=>k?.tick>=r.freeze_end_tick&&k.tick<=until&&(k.round!==n||k.phase!=="round")))return;

    const pre=sample(start,true),post=sample(start,false),last=sample(until,false);
    const stable=group=>group&&roster.every(id=>group.get(id).side===pre.get(id).side);
    if(!pre||!stable(post)||!stable(last)||pre.get(selected).side!==side||pre.get(enemy)?.side!==a.attacker_side||
       [...pre.values()].filter(p=>p.side===side).length!==5||!roster.every(id=>pre.get(id).is_alive)||
       post.get(selected).is_alive||rows.some(({k})=>!Number.isSafeInteger(k.tick)||k.tick<r.freeze_end_tick))return;
    const replies=rows.slice(1).filter(({k})=>k.tick<=until);
    if(replies.some(({k,index})=>!confirmed(k,index)||pre.get(k.attacker)?.side!==k.attacker_side||
       pre.get(k.victim)?.side!==k.victim_side||rows.some(x=>x.k.tick<k.tick&&x.k.victim===k.attacker)))return;

    if(damage.some(({d})=>!Number.isSafeInteger(d.tick)))return;
    const hits=damage.map(x=>x.d).filter(d=>d.tick>=r.freeze_end_tick&&d.tick<=until);
    if(hits.some(d=>!pre.has(d.fields?.victim_steamid)))return;
    const fatal=k=>{
      const deaths=hits.filter(d=>d.tick===k.tick&&d.fields?.victim_steamid===k.victim);
      const d=deaths[0],f=d?.fields;
      const source=analysis.kill_events.find(e=>e?.round===n&&e.tick===k.tick);
      return source?.weapon===k.weapon&&deaths.length===1&&gunHit(d)&&f.health_after===0&&f.attacker_steamid===k.attacker&&
        f.attacker_side===k.attacker_side&&f.victim_side===k.victim_side&&normalize(f.weapon)===normalize(k.weapon);
    };
    if(!fatal(a))return;
    const target=hits.filter(d=>d.fields?.victim_steamid===enemy);
    const next=replies[0],b=next?.k;
    const item={event,side,enemy,until,kind:"other"};
    if(!confirmed(a,first.index,"traded",replies.some(x=>x.k.victim===enemy)))return;
    if(b?.victim===enemy){
      if(!confirmed(b,next.index,"trade_kill")||!fatal(b))return;
      const after=sample(b.tick,false);
      if(!stable(after)||after.get(enemy).is_alive||!after.get(b.attacker).is_alive||
         replies.slice(1).some(x=>x.k.tick<=after.get(enemy).tick))return;
      // Earlier support is a separate claim. A frame may precede the last hit.
      if(target.some((d,i)=>!gunHit(d)||d.tick===start||d.tick>b.tick||d.fields.attacker_side!==side||
         d.fields.victim_side!==a.attacker_side||pre.get(d.fields.attacker_steamid)?.side!==side||
         rows.some(x=>x.k.victim===d.fields.attacker_steamid&&x.k.tick<=d.tick)||
         i&&(target[i-1].tick===d.tick||target[i-1].fields.health_after!==d.fields.health_before)))return;
      const before=target.filter(d=>d.tick<=pre.get(enemy).tick).at(-1);
      if(pre.get(enemy).health!==(before?.fields.health_after??target[0].fields.health_before))return;
      const together=target.filter(d=>d.tick>=start-analysis.tick_rate&&d.tick<start);
      const support=together.find(d=>d.fields.attacker_steamid===b.attacker);
      const shared=support&&together.some(d=>d.fields.attacker_steamid===selected);
      const full=target[0].fields.health_before===100&&target.every(d=>d.tick>start&&d.fields.attacker_steamid===b.attacker);
      return {...item,kind:"trade",mate:b.attacker,reply:b.tick,support:shared?support.tick:null,full};
    }
    if(replies.some(x=>x.k.victim_side!==side)||
       !last.get(enemy).is_alive||target.some(d=>d.fields.attacker_steamid!==selected||d.tick>=start))return item;
    let hp=100;
    for(const d of target){
      if(!gunHit(d)||d.fields.attacker_side!==side||d.fields.victim_side!==a.attacker_side||
         d.fields.health_before!==hp)return;
      hp=d.fields.health_after;
    }
    if(!hp||post.get(enemy).health!==hp||last.get(enemy).health!==hp||
       pre.get(enemy).health!==(target.filter(d=>d.tick<=pre.get(enemy).tick).at(-1)?.fields.health_after??100))return;
    const second=b?.attacker===enemy&&fatal(b)?b.tick:null;
    const hit=target.at(-1)?.tick;
    const wounded=hit>=start-analysis.tick_rate?{hit,hp}:null;
    return {...item,kind:"gap",second,secondVictim:second?b.victim:null,wounded};
  }

  function coachReview() {
    const openings=[],moments=coachMoments(null,openings);
    const choices=["CT","T"].map(side=>{
      const pool=openings.filter(x=>x.side===side);
      const gaps=pool.filter(x=>x.kind==="gap"),trades=pool.filter(x=>x.kind==="trade");
      if(gaps.length<2||!trades.length)return;
      const double=gaps.some(x=>x.second),shared=trades.some(x=>x.support);
      const wound=gaps.find(x=>x.wounded)?.wounded;
      const problem=double?" В одном из них он следом убил ещё и твоего напарника. Остались втроём против пятерых.":
        wound?" В одном из них ты оставил ему "+wound.hp+" HP.":"";
      const contrast=shared?"При размене вы с напарником успели попасть по одной цели ещё до твоей смерти. Напарник добил соперника, и стало 4 в 4.":
        trades.some(x=>x.full)?"А в раунде с разменом напарник сам снял сопернику все 100 HP уже после твоей смерти. Сразу стало 4 в 4.":
        "Когда напарник разменял тебя следующим фрагом, вы вернулись в 4 в 4.";
      const action=shared?
        "Сыграйте так же в паре. Заранее решите, кто даёт первый контакт. Сразу назови цель, чтобы второй успел попасть по тому же сопернику, пока ты ещё в дуэли.":
        side==="T"?"Перед пиком скажи второму, какой угол открываешь. Выходи под его «готов», второй пикает туда же сразу за тобой. Так у CT меньше шансов сыграть два отдельных 1 в 1.":
        "Если держите точку вдвоём, заранее решите, кто встречает первым. Пока напарник не готов поддержать, по возможности оттянись за укрытие и выйди вместе с ним.";
      return {side,pool,gaps:gaps.length,
        fact:"В "+gaps.length+" из "+pool.length+" раундов, где ты погиб первым до установки, команда осталась в меньшинстве, а соперник не получил ответного урона."+problem,
        contrast,action,
        drill:"За следующие три матча подними долю быстрых разменов в 4 в 4. Сейчас за "+side+" это "+trades.length+" из "+pool.length+". Считай только такие же раунды, где ты погиб первым до установки."};
    }).filter(Boolean);
    return {moments,priority:choices.sort((a,b)=>b.gaps-a.gaps||b.pool.length-a.pool.length)[0]};
  }

  // Compare same-clock deadlines, never the header default or round tail.
  // Require both starts to agree with elapsed replay ticks since the plant.
  function defuseBudget(plant,tap,restart,death) {
    const valid=b=>{
      const c=b.defuse_clock;
      return c&&typeof b.has_kit==="boolean"&&[c.rate,c.timer,c.duration,c.margin].every(Number.isSafeInteger)&&
        c.rate===analysis.tick_rate&&c.duration>0&&c.margin+c.duration>0&&
        c.timer-c.duration-c.margin===b.tick-plant.tick;
    };
    if(!valid(tap)||!valid(restart)||tap.has_kit!==restart.has_kit||
       tap.defuse_clock.timer!==restart.defuse_clock.timer||tap.defuse_clock.duration!==restart.defuse_clock.duration)return;
    const {margin,duration}=restart.defuse_clock;
    if(Math.abs(margin)<=1||death-restart.tick>=duration+margin)return;
    return {kit:restart.has_kit,margin,duration,previous:restart.tick-tap.tick};
  }

  function defuseDecision(t) {
    const budget=t.budget;
    if(!budget)return "После фрага не обязательно сразу садиться до конца. Если есть запас на тап и полный дефьюз, дай звук и встреть пик. Если времени впритык, держи до конца — при отмене придётся начинать заново. По записи неясно, был ли запас.";
    const {kit,margin,previous}=budget;
    const gear=kit?"С китами":"Без китов";
    if(margin<0)return gear+" ты уже не успевал, даже если бы не отпускал бомбу. Даже мгновенная отмена и новый старт тут уже не помогли бы.";
    const fact=gear+" ты успевал закончить дефьюз. ";
    if(margin>previous+1)return fact+"Запас был больше, чем у тебя занял прошлый тап вместе с дуэлью и возвратом на бомбу. По таймеру был вариант ещё раз дать звук и встретить пик. Если соперник не выходит, не затягивай — разминировать придётся с нуля.";
    if(margin<previous-1)return fact+"На повтор прошлого розыгрыша в том же темпе времени уже не хватало. Держать до конца — разумный вариант. Если отпускаешь, на дуэль и возврат нужно меньше времени, чем в прошлый раз.";
    return fact+"После отмены придётся начинать заново. По таймеру надёжнее держать до конца.";
  }

  // A release, a duel, then a second start still open at the lethal hit.
  // Abort can trail death by one tick. Only paired deadlines support timing.
  function soloDefuse(r,rows,damage,confirmed,sample) {
    if(r.player_side!=="CT"||r.winner_side!=="T"||!Array.isArray(analysis.bomb_events)||rows.length<2)return;
    const bombs=analysis.bomb_events.filter(b=>b?.round===r.round);
    const plants=bombs.filter(b=>b.event_type==="planted");
    if(plants.length!==1||!["A","B"].includes(plants[0].site)||
       bombs.some(b=>!Number.isSafeInteger(b.tick)||b.tick<r.freeze_end_tick||b.tick>r.end_tick))return;
    const plant=plants[0];
    if(bombs.some(b=>b!==plant&&b.tick<=plant.tick&&
       (b.tick===plant.tick||!["plant_begin","plant_aborted"].includes(b.event_type))))return;
    const attempts=bombs.filter(b=>b.tick>plant.tick).sort((a,b)=>a.tick-b.tick);
    if(attempts.length<4||attempts.length%2||attempts.some((b,i)=>
      b.player_steamid!==selected||b.event_type!==(i%2?"defuse_aborted":"defuse_start")||
      b.tick<=(i?attempts[i-1]:plant).tick))return;
    const [tap,release,restart,abort]=attempts.slice(-4);
    const planter=sample(plant.tick,true)?.get(plant.player_steamid);
    if(!planter?.is_alive||planter.side!=="T"||
       damage.some(({d})=>d.fields?.attacker_steamid===selected&&d.tick>=restart.tick&&d.tick<=abort.tick&&gunHit(d)))return;
    const [frag,loss]=rows.slice(-2),a=frag.k,b=loss.k;
    if(!(release.tick<a.tick&&a.tick<restart.tick&&restart.tick<b.tick&&abort.tick===b.tick+1)||
       rows.at(-3)?.k.tick>=tap.tick||a.attacker!==selected||b.victim!==selected||
       a.attacker_side!=="CT"||b.attacker_side!=="T"||a.victim===b.attacker||
       !confirmed(a,frag.index)||!confirmed(b,loss.index))return;
    for(const k of [a,b]){
      const hits=damage.filter(({d})=>d.tick===k.tick&&d.fields?.victim_steamid===k.victim);
      if(hits.length!==1||!gunHit(hits[0].d))return;
      const f=hits[0].d.fields;
      if(f.health_after!==0||f.attacker_steamid!==k.attacker||f.attacker_side!==k.attacker_side||f.victim_side!==k.victim_side)return;
    }
    const event=coachEvent({source:"kills",player:selected,round:r.round,index:loss.index,tick:b.tick,action:"death"});
    if(!event)return;
    const alone=(group,enemies,alive=true)=>{
      const ids=[...enemies,...(alive?[selected]:[])];
      return group&&group.get(selected)?.side==="CT"&&[...group.values()].filter(p=>p.is_alive).length===ids.length&&
        ids.every(id=>group.get(id)?.is_alive&&group.get(id).health>0&&group.get(id).side===(id===selected?"CT":"T"));
    };
    const start=sample(tap.tick,true),last=sample(restart.tick,true);
    if(!(last?.get(selected)?.tick>a.tick)||!alone(start,[a.victim,b.attacker])||!alone(sample(a.tick,true),[a.victim,b.attacker])||
       !alone(last,[b.attacker])||!alone(sample(b.tick,true),[b.attacker])||
       !alone(sample(b.tick,false),[b.attacker],false))return;
    return {event,side:"CT",role:"defuser",budget:defuseBudget(plant,tap,restart,b.tick),start:tap.tick,release:release.tick,frag:a.tick,restart:restart.tick,
      end:b.tick,plant:plant.site,plantTick:plant.tick,hp:last.get(selected).health,participants:[selected,a.victim,b.attacker]};
  }

  function coachMoments(onlyRound,openings) {
    const {local_coach:plan,kills,kill_events:log,players,tick_rate:rate}=analysis;
    const windowTicks=plan?.trade_window_ticks;
    if(plan?.partial!==false||!Array.isArray(plan.duel_indices)||!Array.isArray(plan.uncertain_rounds)||
       !Number.isSafeInteger(windowTicks)||windowTicks<1||!Number.isFinite(rate)||rate<1||rate>1024||
       !Array.isArray(log)||!Array.isArray(kills)||!players?.[selected]||analysis.steamid!==selected)return [];
    const roster=Object.keys(players),trades=[];
    if(!roster.every(id=>/^[1-9]\d*$/.test(id)))return [];
    const byRound=new Map();
    kills.forEach((k,index)=>{
      if(!k)return;
      if(!byRound.has(k.round))byRound.set(k.round,[]);
      byRound.get(k.round).push({k,index});
    });
    for(const r of analysis.rounds){
      const n=r.round,side=r.player_side,live=r.freeze_end_tick;
      if((onlyRound!=null&&n!==onlyRound)||!["CT","T"].includes(side)||plan.uncertain_rounds.includes(n)||
         !Number.isSafeInteger(live)||live<=r.start_tick||live>=r.end_tick||r.time_known!==true||!Array.isArray(r.kills))continue;
      const rows=(byRound.get(n)||[]).sort((a,b)=>a.k.tick-b.k.tick);
      const mirror=log.filter(k=>k?.round===n&&k.phase==="round");
      if(rows.length!==r.kills.length||rows.length!==mirror.length)continue;
      const confirmed=(k,index,flag,expected=true)=>{
        if(!coachDuel(k,r,index)||k.is_duel!==true||!["T","CT"].includes(k.attacker_side)||
           !["T","CT"].includes(k.victim_side)||rows.filter(t=>t.k.tick===k.tick).length!==1)return false;
        const source=mirror.filter(t=>t.tick===k.tick),derived=r.kills.filter(t=>t?.tick===k.tick);
        return source.length===1&&derived.length===1&&(!flag||derived[0][flag]===expected)&&
          ["attacker","victim","attacker_side","victim_side","is_duel"].every(key=>source[0][key]===k[key])&&
          derived[0].attacker_side===k.attacker_side&&derived[0].victim_side===k.victim_side;
      };
      const frames=snapshotsByRound.get(n)||[];
      const sample=rosterSampler(r,rows,frames,roster,rate);
      const damage=[];
      if(Array.isArray(analysis.damage_events)){
        analysis.damage_events.forEach((d,index)=>{
          if(d?.round===n)damage.push({d,index});
        });
        damage.sort((a,b)=>a.d.tick-b.d.tick);
        if(openings){
          const opening=openingLoss(r,rows,damage,confirmed,sample,roster,windowTicks);
          if(opening)openings.push(opening);
        }
        const defuse=soloDefuse(r,rows,damage,confirmed,sample);
        if(defuse)trades.push(defuse);
        trades.push(...flashPlays(r,rows,damage,confirmed,sample,rate));
        for(const row of rows){
          if(!confirmed(row.k,row.index,"traded",false))continue;
          const contact=tradeContact(r,rows,row,damage,sample,roster,windowTicks);
          if(!contact)continue;
          const [enemy,,shooter]=contact.participants;
          const loss=rows.find(({k})=>k.tick>contact.end&&k.tick<=contact.start+windowTicks&&
            k.attacker===enemy&&k.victim===shooter&&k.attacker_side===row.k.attacker_side&&k.victim_side===side);
          if(loss&&confirmed(loss.k,loss.index)){
            contact.secondLoss=loss.k.tick;
            contact.consecutive=!rows.some(({k})=>k.tick>contact.end&&k.tick<loss.k.tick);
            // A separate response can be in time for the second death only.
            const later=rows.find(({k})=>k.tick>contact.start+windowTicks&&k.tick<=loss.k.tick+windowTicks&&
              k.victim===enemy&&k.attacker_side===side&&k.victim_side===row.k.attacker_side);
            if(later&&!contact.participants.includes(later.k.attacker)&&confirmed(loss.k,loss.index,"traded")&&confirmed(later.k,later.index,"trade_kill")){
              const before=sample(later.k.tick,true),after=sample(later.k.tick,false);
              if(before?.get(later.k.attacker)?.is_alive&&before.get(later.k.attacker).side===side&&
                 before.get(enemy)?.is_alive&&after?.get(enemy)?.is_alive===false){
                contact.later=later.k.tick;
                contact.participants.push(later.k.attacker);
              }
            }
          }
          trades.push(contact);
        }
      }
      for(let i=1;i<rows.length;i++){
        const {k:a,index:first}=rows[i-1],{k:b,index:reply}=rows[i];
        if(a.tick<live||b.tick<=a.tick||b.tick-a.tick>windowTicks||a.attacker!==b.victim||
           a.victim_side!==b.attacker_side||a.attacker_side!==b.victim_side||
           new Set([a.attacker,a.victim,b.attacker]).size!==3)continue;
        const role=b.attacker===selected?"reply":a.attacker===selected?"answered":a.victim===selected?"covered":null;
        if(!role)continue;
        const personal=role==="reply"?reply:first;
        const event=coachEvent({source:"kills",player:selected,round:n,index:personal,tick:kills[personal].tick,
          action:role==="covered"?"death":"kill"});
        if(!event)continue;
        if(!confirmed(a,first,"traded")||!confirmed(b,reply,"trade_kill"))continue;

        // Require complete, fresh samples on both sides of the exchange.
        // No assumed 5v5, order within a tick, or missing death filled from HP.
        let before=null,after=null;
        for(const p of frames){
          const t=p.tick;
          if(!Number.isSafeInteger(t)||p.round!==n||t<live||t>r.end_tick)continue;
          if(t<a.tick&&a.tick-t<=rate/4&&(before===null||t>before))before=t;
          if(t>b.tick&&t-b.tick<=rate/4&&(after===null||t<after))after=t;
        }
        if(before===null||after===null)continue;
        const pre=tradeRoster(frames,n,before,roster),post=tradeRoster(frames,n,after,roster);
        if(!pre||!post||pre.get(selected).side!==side)continue;
        const dead=new Set(rows.slice(0,i-1).map(row=>row.k.victim));
        if(dead.size!==i-1||rows.some(({k})=>!pre.has(k.victim)||pre.get(k.victim).side!==k.victim_side)||
           ![a,b].every(k=>pre.get(k.attacker)?.side===k.attacker_side)||
           [a.attacker,a.victim,b.attacker].some(id=>dead.has(id)))continue;
        if(!roster.every(id=>{
          const p=pre.get(id),q=post.get(id);
          return q.side===p.side&&p.is_alive===!dead.has(id)&&
            q.is_alive===(!dead.has(id)&&id!==a.victim&&id!==b.victim);
        }))continue;
        const livePlayers=roster.filter(id=>post.get(id).is_alive);
        const us=livePlayers.filter(id=>post.get(id).side===side).length,them=livePlayers.length-us;
        if(!us||!them)continue;
        const plants=(analysis.bomb_events||[]).filter(p=>p?.round===n&&p.event_type==="planted");
        const plant=plants.length===1&&Number.isSafeInteger(plants[0].tick)&&plants[0].tick>=live&&
          plants[0].tick<a.tick&&["A","B"].includes(plants[0].site)&&
          !analysis.bomb_events.some(p=>p?.round===n&&["defused","exploded"].includes(p.event_type)&&
            (!Number.isSafeInteger(p.tick)||p.tick<=b.tick))?plants[0].site:null;
        const trade={event,role,side,us,them,plant,plantTick:plant?plants[0].tick:null,first,reply,start:a.tick,end:b.tick,
          participants:[a.attacker,a.victim,b.attacker]};
        trade.follow=afterTrade(trade,rows,i,post,confirmed,sample,damage,rate,windowTicks);
        trades.push(trade);
      }
    }
    return trades;
  }

  // Show a change of decision, not a quota of kills by role. Keep ordinary
  // exchanges in the replay links, without manufacturing a correction.
  function coachPicks(moments) {
    const picks=[],themes=new Set(),rounds=new Set();
    const lessons=moments.map(t=>({t,lesson:coachLesson(t)})).filter(x=>x.lesson.action);
    lessons.sort((a,b)=>b.lesson.priority-a.lesson.priority||a.t.start-b.t.start);
    for(const {t,lesson} of lessons){
      if(themes.has(lesson.theme)||rounds.has(t.event.round))continue;
      picks.push(t);
      themes.add(lesson.theme);
      rounds.add(t.event.round);
      if(picks.length===3)break;
    }
    return picks;
  }

  function flashLesson(t) {
    const own=t.role==="thrower",links=[];
    if(t.prior!=null)links.push(["Попадание до флешки",t.prior]);
    links.push(["Флешка",t.start]);
    if(t.hit!==t.end)links.push(["Попадание",t.hit]);
    links.push([t.won?"Фраг вашей команды":"Фраг соперника",t.end]);
    const who=own?"напарник":"ты",grenade=own?"Твоя флешка":"Флешка напарника";
    const result=t.won?(own?"Напарник выиграл дуэль.":"Ты выиграл дуэль."):"Дуэль выиграл соперник.";
    const score=["hurt","ahead"].includes(t.flash)?(t.flash==="hurt"?(own?"У напарника":"У тебя"):"У соперника")+" до флешки · "+t.priorBefore+" → "+t.priorHP+" HP":
      (t.hitEnemy?"У соперника":own?"У напарника":"У тебя")+" перед попаданием · "+t.hp+" HP";
    const base={links,theme:"flash",priority:8,score};
    if(t.flash==="both")return {...base,priority:11,title:"Флешка задела и своего",
      fact:(own?"В момент попадания оба игрока были под твоей флешкой.":"В момент попадания вы с соперником оба были под флешкой напарника.")+" "+result,
      action:own?"Дай напарнику сигнал до броска, чтобы он успел отвернуться. Вам нужен пик, когда под флешкой останется только соперник.":
        "Попроси напарника дать сигнал до броска. Если можешь отвернуться, верни прицел на угол сразу после взрыва.",
      drill:"Оставьте тот же бросок и меняйте момент выхода. Цель — три пика подряд, когда соперник ещё под флешкой, а "+(own?"напарник":"ты")+" уже нет."};
    if(t.flash==="hurt")return {...base,priority:10,title:"Дуэль началась раньше флешки",
      fact:"Соперник снял "+(own?"напарнику":"тебе")+" "+(t.priorBefore-t.priorHP)+" HP ещё до того, как его накрыла флешка. "+
        (t.won?(own?"Напарник всё же выиграл дуэль под твою флешку.":"Ты всё же выиграл дуэль под флешку напарника."):result),
      action:own?"Если хотите прикрыть первый пик, договоритесь о выходе под взрыв. Дай сигнал перед броском, пока напарник ещё может задержаться за укрытием.":
        "Если можешь задержаться за укрытием, открывай угол под взрыв. Так у флешки будет шанс прикрыть уже первый пик.",
      drill:"Повторите выход с тех же мест. Цель — три раза подряд начать перестрелку, когда соперник уже под флешкой."};
    if(t.flash==="ahead")return {...base,title:"Соперник был ранен ещё до флешки",
      fact:(own?"Напарник оставил":"Ты оставил")+" сопернику "+t.priorHP+" HP ещё до флешки. "+result,
      action:"Если хотите разыграть именно выход под флешку, привяжите пик к взрыву. По исходу этой дуэли трудно оценить бросок, ведь соперник уже был ранен."};
    if(t.flash==="recovered")return {...base,priority:9,title:"У соперника флешка держалась дольше",
      fact:grenade+" задела обоих. К моменту попадания "+(own?"у напарника":"у тебя")+" эффект уже закончился, а у соперника ещё действовал. "+result,
      action:own?"Предупреди напарника, что бросок может зацепить и его. Если это повторится, не торопи его с пиком под самый взрыв.":
        "Если своя флешка снова зацепит тебя, по возможности задержи пик. Цель — повторить этот момент, когда под флешкой остался только соперник."};
    return {...base,title:t.won?"Хороший тайминг под флешку":"Флешка попала, но дуэль проиграна",
      fact:t.won?grenade+" задела соперника, и "+who+" успел сделать фраг до конца эффекта.":
        grenade+" задела соперника. Он всё равно успел убить "+(own?"напарника":"тебя")+" под её действием.",
      action:t.won?"Этот тайминг стоит повторять. В момент фрага из двоих под флешкой был только соперник.":
        "Менять бросок по одной такой смерти рано. Если есть свободный напарник, выводите его вторым на размен. Даже под флешкой соперник может ответить."};
  }

  function contactLesson(t) {
    const reply=t.role==="hit";
    const links=[[reply?"Гибель напарника":"Твоя гибель",t.start],[reply?"Твоё попадание":"Попадание напарника",t.end]];
    if(t.secondLoss)links.push([reply?"Твоя гибель":"Гибель напарника",t.secondLoss]);
    if(t.later)links.push(["Размен за второго",t.later]);
    const hit=reply?"Ты попал по сопернику, который убил напарника, но он успел убить и тебя.":
      "Напарник попал по сопернику, который тебя убил, но тот выиграл и вторую дуэль.";
    const base={theme:"contact",priority:5,links,score:"HP соперника при попадании · "+t.hp+" → "+t.left};
    if(t.secondLoss&&t.consecutive){
      const count=t.us===1?"После первой потери это уже был клатч 1 в "+t.them+".":
        "После первой потери было "+t.us+" в "+t.them+", стало "+(t.us-1)+" в "+t.them+".";
      const fact=hit+" "+count;
      if(t.them===1&&t.us>=2)return {...base,priority:10,title:"Против последнего потеряли двоих",
        fact:"После первой потери у вас оставалось "+t.us+" в 1. "+(reply?"Ты снял":"Напарник снял")+
          " последнему "+(t.hp-t.left)+" HP одним попаданием, но он убил и "+(reply?"тебя.":"напарника.")+(t.later?" Разменяли только второго.":""),
        action:reply?"Если есть время, дождись ещё одного напарника. В большинстве выгодно выйти вдвоём по одному сигналу, чтобы последний не получил две отдельные дуэли.":
          "Если знаешь, где последний, сразу назови место. У ребят есть шанс выйти вдвоём, пока соперник не получил ещё одну дуэль один на один."};
      if(t.later)return {...base,priority:9,title:"Ответили только за второго",
        fact:fact+" Его всё-таки разменяли, но уже за второго.",
        action:reply?"Если третий успевает помочь, дай ему короткий сигнал перед повторным выходом. Он смог убить того же соперника, но уже после твоей смерти.":
          "Назови позицию соперника сразу после контакта. Важно, чтобы второй и третий могли подхватить один бой, пока оба ещё живы."};
      return {...base,priority:7,title:t.us===1?"Второго уже некому было разменять":t.us===t.them+1?"Большинство ушло за две дуэли":"Один соперник выиграл обе дуэли",
        fact,action:reply?"Если собираетесь пикать вдвоём, дай первому знать, когда готов выйти. Подключайся по его сигналу, пока вы оба можете стрелять.":
          "Если время позволяет, дождись от второго «готов» перед пиком. Тогда у вас будет шанс дать урон вдвоём ещё до первой потери."};
    }
    // An isolated non-lethal hit proves neither a missed opportunity nor a
    // safe route to disengage. Keep it in the evidence, not the advice.
    return base;
  }

  function tradeLesson(t) {
    const {role,side,us,them,plant}=t,own=role==="reply",first=role==="answered";
    const middle=first?[us+1,them]:[us,them+1];
    const base={theme:plant?"plant":"numbers",priority:plant?7:4,
      score:`${us+1} в ${them+1} → ${middle.join(" в ")} → ${us} в ${them}`,
      links:[[first?"Твой фраг":own?"Гибель напарника":"Твоя гибель",t.start],
        [first?"Ответ соперника":own?"Твой размен":"Размен напарника",t.end]]};
    if(plant)base.links.unshift(["Установка на "+plant,t.plantTick]);
    const balance=us+" в "+them,follow=t.follow;
    if(follow){
      base.score+=" → "+(us-1)+" в "+them;
      if(follow.finish)base.score+=" → "+(us-1)+" в 0";
    }
    if(follow?.kind==="together")return {...base,priority:9,title:"Последнего разыграли вдвоём",
      fact:"Остались "+balance+". Напарник попал по последнему раньше тебя. Ты оставил ему "+follow.left+" HP и погиб. Тот же напарник тебя разменял.",
      action:"Такой тайминг стоит повторять. Подключайся, пока напарник ещё в бою. Если ждать его смерти, соперник сможет драться с вами по одному.",
      links:[...base.links,["Попадание напарника",follow.support],["Твоё попадание",follow.hit],["Твоя гибель",follow.loss],["Размен напарника",follow.finish]]};
    if(follow?.kind==="twice")return {...base,priority:8,title:"Два размена подряд",
      fact:"После твоего размена стало "+balance+". Последний убил ещё одного тиммейта, и ты снова ответил фрагом.",
      action:"Здесь сработала игра вторым номером. Если тиммейт уже в бою, выгоднее подключиться сразу, чем идти в обход. За это время соперник может сменить позицию.",
      links:[...base.links,["Вторая потеря",follow.loss],["Второй размен",follow.finish]]};
    if(follow?.kind==="split")return {...base,priority:9,title:us===them+1?"После размена потеряли большинство":"Сохрани роль второго на постпленте",
      fact:"После размена на "+plant+" осталось "+balance+". Ты оставил одному CT "+follow.left+" HP, но тебя убил другой. Стало "+(us-1)+" в "+them+".",
      action:"У тебя было "+follow.hp+" HP, у тиммейта "+follow.partnerHP+" HP. Если успеваете поменяться, пусть он встречает CT первым, а ты играй на размен. У него больше шансов пережить ответный урон.",
      links:[...base.links,["Попадание по первому CT",follow.hit],["Фраг другого CT",follow.loss]]};
    if(plant&&side==="T"&&us>them&&first)return {...base,title:"Фраг на постпленте и быстрый ответ CT",
      fact:"После установки на "+plant+" ты сделал фраг, но тебя тут же разменяли. У команды осталось "+balance+".",
      action:"Если после фрага есть куда отойти, спрячься от второго CT. Пусть тратит время на тебя, пока бомба тикает. Снова открыться можно под контакт напарника."};
    if(plant&&side==="T"&&us>them&&own)return {...base,title:"После размена время работает на вас",
      fact:"Бомба уже стояла на "+plant+". Ты разменял напарника и сохранил большинство. Осталось "+balance+".",
      action:"Если можешь контролировать бомбу из укрытия, играй от звука разминирования. Искать ещё одну дуэль сейчас незачем."};
    if(plant&&side==="CT"&&own&&us<=2)return {...base,title:us===1?"Ретейк остался на тебе":"На ретейке сохранилась пара",
      fact:"После установки на "+plant+" ты разменял напарника. Осталось "+balance+". "+(us===1?
        "Теперь, пока ты разминируешь, тебя некому прикрыть.":"Вдвоём ещё можно разделить роли, но после следующей потери прикрывать дефьюз будет некому."),
      action:us===1?"Если успеваешь начать дефьюз дважды, дай звук и встреть возможный пик. Если времени только на одну попытку, на фейк его уже нет.":
        "Если добрались до бомбы вдвоём, сразу назови, кто садится на дефьюз. Второй прикрывает его на случай пика."};
    if(own&&us===1&&them>1&&!plant)return {...base,title:"Размен оставил тебя одного",
      fact:"Ты разменял напарника, но остался 1 в "+them+". Теперь тебя некому разменять.",
      action:"Если рядом есть укрытие, закройся от одного соперника, пока играешь против другого. В клатче тебе выгодна серия дуэлей один на один."};
    return base;
  }

  function coachLesson(t) {
    if(t.role==="defuser")return {theme:"plant",priority:11,title:"1 в 1 на бомбе · когда стоит держать до конца",
      fact:"На "+t.plant+" ты остался один против двоих. Ты отпустил бомбу и выиграл дуэль. Когда снова сел на дефьюз, тебя убил последний.",
      score:"1 в 2 → 1 в 1 · перед последней попыткой у тебя "+t.hp+" HP",
      action:defuseDecision(t),
      links:[["Установка",t.plantTick],["Начало дефьюза",t.start],["Отпустил бомбу",t.release],["Выход в 1 в 1",t.frag],
        ["Повторный дефьюз",t.restart],["Гибель",t.end]]};
    return t.flash?flashLesson(t):t.hitIndex!=null?contactLesson(t):tradeLesson(t);
  }


  function coachCard(e){
    const r=reviewRound(e,false),k=analysis.kills[e.index],kill=e.action==="kill";
    const rate=analysis.tick_rate,timed=Number.isFinite(rate)&&rate>=1&&rate<=1024;
    const frames=timed?reviewFrames(e,r,rate):null;
    const health=frames?.facts[0]??"Нет надёжного интервала для HP.";
    const clock=timed&&r.time_known!==false&&Number.isSafeInteger(r.freeze_end_tick)&&r.freeze_end_tick>r.start_tick&&r.freeze_end_tick<=e.tick&&r.freeze_end_tick<r.end_tick?
      roundTimeLabel(analysis,e.round,e.tick):"—";
    const opponent=analysis.players?.[kill?k.victim:k.attacker]?.name;
    const flags=(k.thrusmoke===true?" · через дым по DEM":"")+(kill&&k.attackerblind===true?" · в ослеплении по DEM":"");
    return `<b>R${e.round} · ${kill?"Фраг":"Гибель"}</b>
      <div>${clock==="—"?"Время неизвестно":"+"+esc(clock)} · ${esc(reviewResult(r))}</div>
      <div>${esc(health)}</div>
      <div class="ti-row"><small>${kill?"Твой фраг":"Фраг соперника"} · ${esc(k.weapon||"—")}${opponent?" · соперник "+esc(opponent):""}${flags}</small></div>`;
  }
  function localSteps(){
    const plan=analysis.local_coach;
    const steps=(plan?.steps||[]).map((_,i)=>{
      const step=verifiedStep(i);
      if(!step)return "";
      const action=step.action==="kill"?"Фраг":"Гибель";
      const effect=plan.steps[i].through_smoke===true?" · через дым по DEM":plan.steps[i].flash===true?" · стрелявший ослеплён по DEM":"";
      const rd=analysis.rounds.find(r=>r.round===step.round);
      const time=rd.time_known===false?"—":roundTimeLabel(analysis,step.round,step.tick);
      return `<article class="evidence"><b>R${step.round} · ${time} · ${action}${effect}</b>
        <button data-local-step="${i}">2D</button> <button data-local-step="${i}" data-spatial="true">3D</button></article>`;
    }).join("");
    return box("События игрока",
      (steps&&(plan?.uncertain_rounds?.length||plan?.partial||!Array.isArray(analysis.timeline?.events))?
        note("Недостаточно данных для полного разбора. Показаны только подтверждённые события."):"")+
      (steps?grid(steps):
      note("Недостаточно данных для подтверждения эпизодов выбранного игрока.")));
  }
  document.addEventListener("change", (e) => {
    const scope = e.target.dataset.assignment;
    if (!scope) return;
    const choices = savedRoles(),
      expanded = q("#round-roles").open;
    if (e.target.value) choices[scope] = e.target.value;
    else delete choices[scope];
    try {
      localStorage.setItem(roleKey(), JSON.stringify(choices));
    } catch {
      alert("Не удалось сохранить выбор роли");
      route("coach");
      return;
    }
    nextIntent();
    q("#coachState").textContent = "Роли обновлены";
    q("#coachOutput").textContent = "Запусти новый разбор с выбранными ролями.";
    route(active);
    q("#round-roles").open = expanded;
    renderCoachEpisodes();
    renderDeathReviews();
  });
  function coach() {
    return `<details class="coach-events"><summary>События игрока и повторы</summary>${localSteps()}</details>`+
      `<div class="ti-row">${go("profile")}${go("episodes","Ключевые эпизоды")}${go("training")}</div>`;
  }
  function preview(item) {
    let w;
    try {
      w = episodeWindow(item);
    } catch (e) {
      return note(e.message);
    }
    const r = analysis.rounds.find((x) => Number(x.round) === Number(item.round));
    const clock = Number.isFinite(analysis.tick_rate) && analysis.tick_rate>0 &&
      r.time_known!==false && r.freeze_end_tick>r.start_tick && r.freeze_end_tick<=w.start;
    const range = clock ? [w.start,w.end].map(v=>roundTimeLabel(analysis,w.round,v)).join("–")
      : "время недоступно";
    const samples = (snapshotsByRound.get(Number(item.round)) || []).filter(
      (s) => s.steamid === selected && s.tick >= w.start && s.tick <= w.end,
    );
    const frame = new Map();
    for (const p of snapshotsByRound.get(Number(item.round)) || []) {
      if (
        p.tick <= item.tick &&
        item.tick - p.tick <= analysis.tick_rate &&
        (!frame.has(p.steamid) || frame.get(p.steamid).tick < p.tick)
      )
        frame.set(p.steamid, p);
    }
    const line = frame.size && mapData ? radar([samples, ...[...frame.values()].map((p) => [p])], true) : "";
    const label=id=>esc(analysis.players?.[id]?.name || "Игрок");
    const sameTick=(analysis.kills||[]).filter((k,i)=>k.tick===item.tick && coachDuel(k,r,i) &&
      [k.attacker,k.victim].map(String).includes(selected));
    const feed=sameTick.map(k=>`<div>${label(k.attacker)} <em>${esc(k.weapon||"→")}</em> ${label(k.victim)}</div>`).join("");
    return `<div class="ti-preview map-label ${coverClass(analysis.map_name)}" data-round="${Number(w.round)}" data-tick="${Number(item.tick)}">${line}<small>${esc(analysis.map_name)}</small><strong>${esc(analysis.players?.[selected]?.name || analysis.player_name)}</strong><div class="aq-feed">${feed}</div><span>R${w.round} · ${range} · ${roundTimeLabel(analysis,w.round,w.tick)}</span></div>`;
  }
  let playlistState;
  function catalog(host) {
    const reportKey=reviewKey();
    if (playlistState?.reportKey!==reportKey)
      playlistState={reportKey,category:"0",filter:""};
    let toolbar = q("#ti-categories");
    if (!toolbar) {
      toolbar = document.createElement("div");
      toolbar.id = "ti-categories";
      toolbar.className = "ti-row ti-actions";
      host.before(toolbar);
    }
    const options = [
      "Все",
      "Эйс",
      "Мультикилл",
      "Клатч",
      "Первая дуэль",
      "Сигнал",
      "Смерть",
      "Тактика",
      "Гранаты",
      "AWP",
      "Бомба",
    ];
    toolbar.innerHTML = options
      .map((v, i) => `<button data-cat="${i}" class="${i ? "" : "active"}">${v}</button>`)
      .join("");
    const cards = [...host.querySelectorAll("[data-kind]")];
    const positions = new Map(cards.map((card,index)=>[card,index]));
    const picker = document.createElement("select");
    picker.setAttribute("aria-label", "Эпизоды раунда");
    picker.add(new Option("Все раунды", ""));
    const rounds = new Map(cards.map(c => [c,c.dataset.round]));
    for (const n of new Set(rounds.values())) if (n) picker.add(new Option("Раунд " + n, n));
    const total = document.createElement("output");
    toolbar.append(picker, total);
    q("#aq-playlist")?.remove();
    const list=document.createElement("div");
    list.id="aq-playlist";
    list.setAttribute("aria-label","Выбор эпизода");
    host.prepend(list);
    const matches=(card,key)=>key==="0" || card.dataset.tags.split(",").includes(key);
    picker.value=playlistState.filter;
    if (picker.selectedIndex<0) picker.value="";
    function select(card) {
      playlistState={reportKey,category,filter:picker.value,round:card?.dataset.round,tick:card?.dataset.tick};
      cards.forEach(c=>c.hidden=c!==card);
      const index=String(cards.indexOf(card));
      for(const button of list.children)
        button.setAttribute("aria-pressed",String(button.dataset.index===index));
    }
    let category = playlistState.category;
    function filter() {
      const scoped=cards.filter(c=>!picker.value || rounds.get(c)===picker.value);
      for (const x of toolbar.querySelectorAll("[data-cat]")) {
        const active = x.dataset.cat === category;
        x.classList.toggle("active", active);
        x.setAttribute("aria-pressed", String(active));
        x.textContent=options[x.dataset.cat]+" · "+scoped.filter(c=>matches(c,x.dataset.cat)).length;
      }
      const visible=scoped.filter(c=>matches(c,category));
      list.replaceChildren(...visible.map(card=>{
        const button=document.createElement("button");
        button.dataset.index=positions.get(card);
        const {round,tick,kind,outcome}=card.dataset;
        button.innerHTML=`<strong>R${round}</strong><span>${esc(kind)}<em>${esc(outcome)}</em></span><small>${roundTimeLabel(analysis,Number(round),Number(tick))}</small>`;
        button.onclick=()=>select(card);
        return button;
      }));
      list.hidden=!visible.length;
      list.scrollTop=0;
      select(visible.find(c=>c.dataset.round===playlistState.round && c.dataset.tick===playlistState.tick) || visible[0]);
      const marked=list.querySelector('[aria-pressed="true"]');
      if (marked) list.scrollTop=Math.max(0,marked.offsetTop-list.offsetTop-list.clientHeight/2);
      total.textContent=visible.length+" / "+cards.length;
      q("#ti-no-events")?.remove();
      if (!visible.length && cards.length)
        host.insertAdjacentHTML("beforeend", '<p id="ti-no-events">Нет эпизодов по выбранным фильтрам.</p>');
    }
    picker.onchange = filter;
    toolbar.onclick = (e) => {
      const b = e.target.closest("[data-cat]");
      if (!b) return;
      category = b.dataset.cat;
      filter();
    };
    filter();
  }
  function versus(a, b) {
    const legacy=analysis.analysis_version!==REPORT_VERSION;
    const partial=analysis.local_coach?.partial||analysis.timeline?.unavailable||
      ["partial","unavailable"].includes(analysis.timeline?.status)||analysis.timeline?.diagnostics?.sources?.kills?.skipped;
    const live=Array.isArray(analysis.kills)&&Array.isArray(analysis.rounds)&&analysis.rounds.length>0&&analysis.rounds.every(Boolean);
    const {kills,openings}=live?duelEvents(analysis.rounds):{kills:[],openings:[]};
    const uncertain=partial||!live||!kills.length||analysis.local_coach?.uncertain_rounds?.length;
    const pair=[a,b].map(x=>{
      const frags=kills.filter(k=>String(k.attacker)===x.id);
      const hsPct=!uncertain&&frags.length&&frags.every(k=>typeof k.headshot==="boolean")
        ?Math.round(100*count(frags,k=>k.headshot)/frags.length):null;
      return {...x,frags,hsPct};
    });
    const comparable=!legacy&&!partial&&a.source&&a.source===b.source&&a.rounds&&a.rounds===b.rounds;
    const fields=[["K/D","kd"],["ADR","adr"],["KAST %","kast"],["Рейтинг","rating"],
      ["Фраги","kills"],["Смерти","deaths"],["Помощь","assists"],["Урон гранатами","utility"],["Доля K+A, %","points"]];
    const center=fields.map(([label,key])=>{
      const x=a[key],y=b[key];
      if(key==="rating"&&x==null&&y==null)return "";
      const max=comparable&&[x,y].every(n=>n!=null&&Number.isFinite(Number(n)))?Math.max(x,y):0;
      const bars=max?`<i style="width:${pct(x,max)}%"></i><i style="width:${pct(y,max)}%"></i>`:"";
      return `<div class="aq-pair"><b>${esc(fmt(x))}</b><span>${label}</span><b>${esc(fmt(y))}</b>${bars}</div>`;
    }).join("");
    const profiles=pair.map((x,i)=>{
      const tone=i?"blue":"orange";
      const role=x.id===selected&&Object.hasOwn(roleNames,analysis.role_used)?roleNames[analysis.role_used]:null;
      const kda=[x.kills,x.deaths,x.assists].map(fmt).join(" / ");
      const chart=comparable&&!uncertain?spider(x,pair[1-i],tone):"";
      return `<div class="aq-rival">${badge(x.id,x.name.replace(/^[-_]+(?=.)/u,""),false,tone)}<strong>${esc(x.name)}</strong>
        <small>${x.team?"Команда "+x.team:"Команда неизвестна"}${role?" · "+role+" (роль разбора)":""}</small>
        <b class="aq-kda">${kda}</b><small>K / D / A · ${x.source||"нет сводки"}${x.rounds?" · раундов "+x.rounds:""}</small>
        ${chart}</div>`;
    });
    const direct=kills.filter(k=>[k.attacker,k.victim].map(String).every(id=>id===a.id||id===b.id));
    const warning=[legacy?"Старая версия отчёта.":"",partial?"Телеметрия неполная.":"",
      !comparable?"Шкалы скрыты. Для сравнения нужны одинаковый источник и число сыгранных раундов.":""].filter(Boolean).join(" ");
    return (warning?note(warning):"")+
      '<div class="aq-matchup">'+profiles[0]+'<div class="aq-ratios"><b>'+esc(analysis.map_name||"Матч")+'</b>'+center+'</div>'+profiles[1]+'</div>'+
      note("K/D/A и ADR — из указанного источника. KAST, HS и разбивка T / CT — по событиям. Доля K+A — внутри команды. Прочерк означает нехватку данных.")+
      (direct.length ? `<details class="aq-direct"><summary>Очные дуэли · ${esc(a.name)} ${count(direct,k=>String(k.attacker)===a.id)} : ${count(direct,k=>String(k.attacker)===b.id)} ${esc(b.name)}</summary>
       ${direct.map(k=>duelLink(k,String(k.attacker))).join("")}</details>` : note("Очные дуэли не подтверждены."))+
      grid(...pair.map((x,i)=>{
        const other=pair[1-i];
        const delta=comparable?["adr","kast"].flatMap(k=>{
          if(x[k]==null||other[k]==null)return [];
          const diff=Number((x[k]-other[k]).toFixed(2));
          return [k.toUpperCase()+" "+(diff>0?"+":"")+diff+(k==="kast"?" п.п.":"")];
        }):[];
        const fights=openings.filter(k=>[k.attacker,k.victim].map(String).includes(x.id));
        const wins=count(fights,k=>String(k.attacker)===x.id);
        const deaths=kills.filter(k=>String(k.victim)===x.id);
        const splits=Object.fromEntries(["T","CT"].map(side=>{
          const k=count(x.frags,e=>e.attacker_side===side),d=count(deaths,e=>e.victim_side===side);
          return [side+" · K / D",k+d?k+" / "+d:"—"];
        }));
        const mismatch=live&&kills.length&&x.source==="Табло CS2"&&(x.kills!=null&&x.kills!==x.frags.length||x.deaths!=null&&x.deaths!==deaths.length);
        const clips=fights.map(k=>duelLink(k,x.id)).join("");
        const weapons=new Map();
        for(const k of x.frags){
          const key=aliases[normalize(k.weapon)]||normalize(k.weapon);
          if(!key)continue;
          const item=weapons.get(key)||[k.weapon,0];
          item[1]++;
          weapons.set(key,item);
        }
        return box(x.name,
          (delta.length?note("Разница с "+other.name+" · "+delta.join(" / ")):"")+
          (mismatch?note("В ленте дуэлей K / D — "+x.frags.length+" / "+deaths.length+". Итог на табло может включать фраги после исхода раунда."):"")+
          (uncertain?note("Показаны только подтверждённые эпизоды."):metrics(splits))+
          (clips?`<details class="trend-proof"><summary>Первые дуэли · ${wins} из ${fights.length}</summary>${clips}</details>`:note("Первые дуэли не подтверждены."))+
          (weapons.size?note("Оружие · фраги в дуэлях")+bars([...weapons.values()].sort((a,b)=>b[1]-a[1]).slice(0,3),i?"blue":"orange"):""));
      }));
  }
  function economy() {
    const rounds = analysis.rounds || [];
    const teams = buildMatchTeamContext();
    const buys = {full:"Полная закупка",force:"Форс",eco:"Эко",half:"Частичная закупка",pistol:"Пистолетный"};
    const reasons = {bomb_detonated:"Взрыв бомбы",bomb_defused:"Обезвреживание",ct_win:"Победа CT",t_win:"Победа T",target_saved:"Время вышло",draw:"Ничья",ct_surrender:"CT сдались",t_surrender:"T сдались",unknown:"—"};
    const types = [...new Set(rounds.map((r) => r.own_buy).filter(Boolean))];
    const cards = types.map((type) => {
      const sample = rounds.filter((r) => r.own_buy === type && r.won != null);
      const wins = count(sample, (r) => r.won);
      return box(buys[type] ?? type, row(ring(wins, sample.length), note("Побед " + wins + " из " + sample.length)));
    });
    const paid = new Map();
    for(const entry of analysis.item_events||[]){
      if(entry.event!=="round_buy"||String(entry.fields?.steamid)!==String(selected))continue;
      paid.set(entry.round,paid.has(entry.round)?null:entry.fields.spent);
    }
    const data = rounds
      .map(
        (r) => `<tr data-econ="${esc(r.player_side)}">
     <td><button data-jump="${Number(r.round)}">R${Number(r.round)}</button><details><summary>Состав</summary>${roundBuyDetailsHtml(r.round, teams)}</details></td>
     ${[r.player_side, buys[r.own_buy] ?? r.own_buy, paid.get(r.round)??null, r.own_equipment, buys[r.enemy_buy] ?? r.enemy_buy, r.enemy_equipment, r.score?.join(" : "), reasons[r.win_reason] ?? r.win_reason].map((v) => "<td>" + esc(fmt(v)) + "</td>").join("")}</tr>`,
      )
      .join("");
    return (
      economyWarning() + grid(...cards) +
      box(
        "Экономика раундов",
        note("Средняя стоимость инвентаря с учётом зафиксированных дозакупок. Выданное оружие входит в стоимость, но не в расход. Оценка по стоимости · до $1500 эко, от $3500 полная. Между ними форс при среднем остатке менее $1000, иначе частичная. R1/R13 до $1500 — пистолетный. Прочерк — нет оценки.") +
          '<select id="buySide" aria-label="Сторона"><option value="">Обе стороны</option><option>CT</option><option>T</option></select>' +
          '<div class="table-wrap"><table><thead><tr><th>Раунд</th><th>Сторона</th><th>Закупка</th><th title="Расход игрока по счётчику DEM, без стоимости бесплатной выдачи">Потрачено мной, $</th><th>Инвентарь, $</th><th>Соперник</th><th>Инвентарь, $</th><th>Счёт</th><th>Причина</th></tr></thead><tbody>' +
          data +
          "</tbody></table></div>",
      )
    );
  }
  let series = null,
    seriesError = "",
    mapScope = "",
    roleScope = "";
  const signals = {
    opening_loss: "Проигранная первая дуэль",
    lead: "Первый фраг в проигранном раунде",
    spacing: "Смерть без размена · союзник от 650 ед.",
    reply: "Ответный фраг",
    after_plant: "Игрок жив при установке · раунд проигран",
  };
  function development() {
    if (seriesError)
      return box("Динамика", note(seriesError) + "<button data-reload-series>Повторить</button>");
    if (!series) return note("Читаю сохранённые отчёты…");
    if (series.steamid !== selected) return note("Обнови выборку для выбранного игрока.");
    const group = currentGroup();
    const coverage = note("По времени анализа на этом устройстве, не по дате матча. До " +
      series.limit + " отчётов игрока. При отборе пропущено " + series.skipped +
      ". Сравнение только при известной карте и роли. Использованы сводки, телеметрия проверяется при открытии эпизода." +
      (series.truncated ? " Проверены только последние " + series.scan_limit + " записей." : ""));
    if (!group) return coverage + note("Нет сопоставимых отчётов.") + go("history");
    const filters = row(groupSelect(group), go("history"), "<button data-reload-series>Обновить</button>") + coverage;
    const sample = [...group.recent.ids,...group.prior.ids].map(id=>series.matches[id]);
    function periodBox(title, period) {
      const m = period.metrics;
      const mean = x => x ? fmt(x[0]) + " · n=" + x[1] : "—";
      const fraction = (x,kd=false) => {
        if (!x) return "—";
        const [a,b,n] = x;
        const value = !b ? "—" : kd ? (a/b).toFixed(2) : Math.round(100*a/b)+"%";
        return value + " · " + a + "/" + b + " · n=" + n;
      };
      const count = period.ids.length;
      const dates = period.ids.map(id=>new Date(series.matches[id].analyzed_at*1000).toLocaleDateString("ru"));
      return box(title + " · " + count, !count ? note("Ранее сопоставимых анализов нет.") :
        note(dates.at(-1) + " — " + dates[0]) + metrics({
          "ADR / матч":m.adr?fmtOneDecimal(m.adr[0])+" · n="+m.adr[1]:"—", "K/D":fraction(m.kd,true),
          "Первые дуэли":fraction(m.opening), Клатчи:fraction(m.clutch),
          Выживаемость:fraction(m.survival), "Размены / матч":mean(m.trades),
          "Урон гранат / матч":mean(m.utility),
          "Первые дуэли CT":fraction(m.firstCT), "Первые дуэли T":fraction(m.firstT),
          "Победы CT":fraction(m.outcomesCT), "Победы T":fraction(m.outcomesT),
          "После установки CT":fraction(m.postplantCT), "После установки T":fraction(m.postplantT),
        }));
    }
    return filters +
      grid(periodBox("Недавние анализы",group.recent),periodBox("Предыдущие анализы",group.prior)) +
      note("Недавние — до пяти матчей, не больше половины выборки при двух и более матчах. Остальные — предыдущие. n — матчи с известной метрикой. K/D — сумма фрагов к сумме смертей. Доли — по известным попыткам. Прочерк означает отсутствие оценки.") +
      signalCards(sample);
  }
  function currentGroup(){
    if (series?.steamid !== selected) return null;
    return series.groups.find(g=>g.map===mapScope && g.role===roleScope) ||
      series.groups.find(g=>g.map===analysis.map_name && g.role===analysis.role_used) || series.groups[0];
  }
  function groupSelect(current){
    return '<select data-scope="cohort" aria-label="Карта и роль">' +
      series.groups.map((g,i)=>`<option value="${i}" ${g===current?"selected":""}>${esc(g.map)} · ${esc(g.role)}</option>`).join("") + '</select>';
  }
  function proofButtons(r,e){
    return ["2D","3D"].map(mode=>`<button data-proof="${mode}" data-report-id="${esc(r.match_id)}" data-revision="${esc(r.revision)}" data-signal="${esc(e.kind)}" data-round="${e.round}" data-tick="${e.tick}">${mode}</button>`).join("");
  }
  function signalCards(sample){
    const cards = [];
    for (const [kind,label] of Object.entries(signals)) {
      for (const side of ["CT","T"]) {
        const matches = sample.filter(r=>r.evidence.some(e=>e.kind===kind && e.side===side));
        if (!matches.length) continue;
        const eligible = sample.filter(r=>r.opportunities[side][kind]>0);
        const count = kind==="reply" ? matches.length : matches.length+" из "+eligible.length;
        cards.push(box(label+" · "+side,
          note("Матчей с событием · "+count+(matches.length>1 ? ". Повтор события не доказывает ошибку." : ". Единичное наблюдение.")) +
          matches.map(r=>`<details class="trend-proof"><summary>${esc(r.map_name)} · анализ ${new Date(r.analyzed_at*1000).toLocaleString("ru")}</summary>` +
            r.evidence.filter(e=>e.kind===kind && e.side===side).map(e=>
              row("<b>R"+e.round+" · кадр "+e.tick+"</b>",proofButtons(r,e),"<output></output>")).join("")+"</details>").join("")));
      }
    }
    return grid(...cards)+note("Учитываются матчи с известными возможностями для каждого события. Расстояние в плоскости карты по снимку до секунды не доказывает видимость или возможность размена.");
  }
  let pendingSeries=0;
  function loadSeries() {
    const current=analysis,sid=selected,seq=++pendingSeries;
    series=null;
    seriesError="";
    const refresh=()=>{
      if (["performance","training","goals"].includes(active)) route(active);
    };
    api("/api/development/"+encodeURIComponent(sid))
      .then(data=>{
        if (seq!==pendingSeries || current!==analysis || sid!==selected) return;
        if(data?.steamid!==sid||!Array.isArray(data.groups)||!Array.isArray(data.history))
          throw Error("История выбранного игрока недоступна.");
        series=data;
        refresh();
      })
      .catch(err=>{
        if (seq!==pendingSeries || current!==analysis || sid!==selected) return;
        seriesError=err.message;
        refresh();
      });
  }
  async function replayProof(b) {
    const signal = nextIntent(),
      current = analysis,
      sid = selected,
      origin = active;
    const item = { round: Number(b.dataset.round), tick: Number(b.dataset.tick) };
    const out = b.parentElement.querySelector("output");
    const release = busyUntilChange(signal,b,()=>{if(out.textContent==="Открываю…")out.textContent=""});
    out.textContent = "Открываю…";
    try {
      const id = b.dataset.reportId;
      const proof = b.dataset.revision;
      const query = new URLSearchParams({revision:proof,kind:b.dataset.signal,round_number:item.round,tick:item.tick});
      const report = proof ? await api("/api/development/"+encodeURIComponent(sid)+"/proof/"+encodeURIComponent(id)+"?"+query,{signal}) :
        id === current.match_id
          ? current
          : await api("/api/analyses/" + encodeURIComponent(id) + "/" + encodeURIComponent(sid),{signal});
      if (signal.aborted || analysis !== current || active !== origin || !b.isConnected) return;
      if (
        report.match_id !== id ||
        report.steamid !== sid ||
        !report.rounds.some(
          (r) => r.round === item.round && r.start_tick <= item.tick && item.tick <= r.end_tick,
        )
      )
        throw Error("Отчёт изменился. Обнови историю.");
      if (report !== current) {
        installReport(report,id,sid);
        renderAnalysis();
      }
      out.textContent = "";
      const focus = b.dataset.focus || sid;
      if (b.dataset.focus && !Object.hasOwn(report.players||{},focus)) throw Error("Игрок недоступен в отчёте.");
      if (b.dataset.proof === "2D") await jump2D(item, focus, !!proof || !!b.dataset.focus);
      else if (proof) coach3D(item.round,item.tick);
      else openRoundReplay(item.tick, item.round, focus, b.dataset.focus ? item : null);
    } catch (err) {
      if(signal.aborted||!b.isConnected)return;
      out.textContent = err.message;
      status(err.message, "error");
    } finally {
      if(!signal.aborted)release();
    }
  }
  let historyRows = [];
  const knownScore = r => !r.incomplete && Number.isSafeInteger(r.rounds) && r.rounds>0 &&
    [r.wins,r.losses].every(n=>Number.isSafeInteger(n) && n>=0) && r.wins+r.losses===r.rounds;
  function historySummary(rows) {
    if(!rows.length)return note("Совпадений нет. Измени фильтры или сбрось их.");
    const players = new Set(rows.map(r=>r.steamid));
    const matches = new Set(rows.map(r=>r.match_id));
    const totals = {Матчей:matches.size,Игроков:players.size,Отчётов:rows.length};
    if (players.size!==1) return metrics(totals)+note("Для доли побед выбери одного игрока.");
    const complete = rows.filter(r=>r.version===REPORT_VERSION && knownScore(r));
    const wins = count(complete,r=>r.wins>r.losses), losses=count(complete,r=>r.wins<r.losses);
    return '<div class="archive-summary">'+ring(wins,complete.length)+
      metrics({...totals, Победы:wins,Поражения:losses,Ничьи:complete.length-wins-losses})+'</div>'+
      note(complete.length ? "Победы среди отфильтрованных актуальных отчётов с известным исходом · "+wins+"/"+complete.length : "Нет актуальных отчётов с известным исходом.");
  }
  document.addEventListener("toggle",async event=>{
    const panel=event.target;
    if(panel.id!=="profile-transfer"||!panel.open)return;
    const hint=panel.querySelector("[data-recovery]");
    if(!hint)return;
    try{
      const {items,parent}=await api("/api/import/recovery");
      hint.textContent=items.length?"Временные папки в "+parent+" (до 20): "+
        items.map(x=>x.folder+(x.referenced?" (есть ссылка в истории)":" (результат не установлен)")).join(", ")+
        ". Проверьте историю и отчёты до повтора. Закройте все экземпляры, сделайте резервную копию. Перемещайте только проверенную временную папку отдельно. Базу и .telemetry не трогайте.":"";
    }catch{hint.textContent="Не удалось проверить остатки переноса. Сверьте историю перед повтором."}
  },true);
  let activeTransfer=null;
  function transferPanel(){
    if(activeTransfer)queueMicrotask(()=>activeTransfer?.render());
    return '<details id="profile-transfer"><summary>Локальный перенос истории · JSON</summary><div data-recovery role="status"></div>'+
      note("При экспорте выбери игрока в фильтре или все профили. В файл входят личная статистика, телеметрия, локальные пути, занятия" + (captainAllowed ? " и карточки" : "") + ". Храни файл приватно. Исходные DEM и отдельная библиотека материалов не включены.")+
      row('<input placeholder="Полный путь к файлу .json" aria-label="Файл переноса">',
        '<button data-bundle="export">Экспорт</button>','<button data-bundle="import">Импорт</button><button data-import-cancel hidden>Отменить импорт</button>',"<output></output>")+"</details>";
  }
  async function transfer(button){
    if(activeTransfer)return;
    const panel=q("#profile-transfer"),output=panel.querySelector("output");
    const path=panel.querySelector("input").value.trim();
    const profile=q('[data-history-filter="steamid"]');
    const steamid=profile?.value||null;
    const importing=button.dataset.bundle==="import";
    if(!path.toLowerCase().endsWith(".json")){output.textContent="Укажи путь к JSON.";return}
    const who=steamid ? profile.selectedOptions[0].textContent : "все профили";
    if(!confirm((importing?"Импортировать доверенный локальный файл без замены истории":"Экспортировать приватные данные в новый файл")+" · "+who+"? Другие фильтры не применяются."))return;
    const request=button.dataset.bundle;
    const token=importing?Array.from(crypto.getRandomValues(new Uint8Array(16)),b=>b.toString(16).padStart(2,"0")).join(""):"";
    let polling=false,cancelling=false,operation="",message=importing?"Проверяю файл…":"Подготавливаю экспорт…";
    function render(){
      const current=q("#profile-transfer");
      if(!current)return;
      if(activeTransfer&&current!==panel){current.open=true;current.querySelector("input").value=path}
      current.querySelectorAll("[data-bundle],input").forEach(b=>b.disabled=!!activeTransfer);
      const cancel=current.querySelector("[data-import-cancel]");
      cancel.hidden=!activeTransfer||!operation;
      cancel.disabled=cancelling;
      cancel.onclick=async()=>{
        if(!operation||cancelling||activeTransfer!==state)return;
        cancelling=true;
        message="Запрошена отмена…";
        render();
        try{await api("/api/import/cancel?operation="+encodeURIComponent(operation),{method:"POST"})}
        catch(e){if(activeTransfer===state){cancelling=false;message=e.message;render()}}
      };
      current.querySelector("output").textContent=message;
    }
    const state=activeTransfer={render};
    render();
    const watch=setInterval(async()=>{
      if(polling||cancelling)return;
      polling=true;
      try{
        const p=await api("/api/"+request+"/progress");
        if(activeTransfer!==state||cancelling||!Number.isFinite(p.bytes))return;
        if(importing){
          if(p.operation!==token)return;
          operation=p.phase==="Завершение"?"":p.operation;
          message=p.phase+" · отчётов "+p.done+" · прочитано "+(p.bytes/1048576).toFixed(1)+" / "+(p.total/1048576).toFixed(1)+" МиБ";
        }else message="Экспорт · отчётов "+p.done+"/"+p.total+" · "+(p.bytes/1048576).toFixed(1)+" МиБ";
        render();
      }catch{/* The POST reports final status. */}
      finally{polling=false}
    },800);
    try{
      const data=await api("/api/"+request+(importing?"?operation="+token:""),{method:"POST",body:{path,steamid}});
      clearInterval(watch);
      operation="";
      if(importing){
        message="Импортировано отчётов · "+data.imported;
        if(data.unverified)message+=". Требуют проверки · эпизоды занятий: "+(data.unverified.proofs||0)+
          ", контакты карточек: "+(data.unverified.contacts||0)+". Отметки сохранены. Сверьте эпизоды с исходным отчётом.";
        await loadHistory();
        if(data.unverified && q("#profile-transfer"))q("#profile-transfer").open=true;
        if(analysis)loadSeries();
        status(message);
      }
      else message="Экспортировано отчётов · "+data.exported;
    }catch(err){message=err.message}
    finally{activeTransfer=null;clearInterval(watch);render()}
  }
  function history(rows) {
    historyRows = archive = rows;
    if (!rows.length) return transferPanel()+note("Нет сохранённых анализов");
    function options(field,label) {
      const values = new Map();
      for (const r of rows) if(r[field] && !values.has(r[field]))
        values.set(r[field],field==="steamid" ? (r.player_name||"Игрок")+" · профиль "+(values.size+1) : r[field]);
      return `<select data-history-filter="${field}" aria-label="${label}"><option value="">${label}</option>`+
        [...values].map(([v,name])=>`<option value="${esc(v)}">${esc(name)}</option>`).join("")+"</select>";
    }
    return (
      '<div id="ti-history-summary">'+historySummary(rows)+'</div>'+
      '<div class="archive-tools">'+row(options("steamid","Все игроки"),options("map_name","Все карты"),options("role_used","Все роли"))+
      row(
        '<select id="sortReports" aria-label="Сортировка"><option value="analyzed_at">Сначала новые</option><option value="adr">ADR ↓</option><option value="kd">K/D ↓</option></select>',
        '<input id="ti-search" placeholder="Карта или игрок" type="search" aria-label="Поиск матчей">',
        '<select id="ti-completeness" aria-label="Полнота отчёта"><option value="">Все отчёты</option><option value="complete">Текущие сводки</option><option value="partial">Неполные</option><option value="old">Старые версии</option></select>',
        '<select id="ti-result" aria-label="Результат"><option value="">Все результаты</option><option>Победа</option><option>Поражение</option><option>Ничья</option></select>',
        '<button id="archive-clear">Сбросить</button>',
      ) + '</div>'+
      `<div class="table-wrap"><table class="archive-games"><thead><tr>${["Карта", "Игрок", "Счёт", "Результат", "Дата анализа", "Рейтинг", "Детали", ""].map(k=>"<th>"+k+"</th>").join("")}</tr></thead><tbody>${rows
        .map((r,i)=>{
          const known=knownScore(r), verdict=known?result(r.wins,r.losses):"—";
          const date=Number.isFinite(r.analyzed_at)&&r.analyzed_at>0?new Date(r.analyzed_at*1000):null;
          const day=date&&Number.isFinite(date.getTime())?date.toLocaleDateString("ru-RU"):"—";
          const value=v=>Number.isFinite(v)?esc(fmt(v)):"—";
          const status=r.incomplete?"Неполный отчёт":r.version!==REPORT_VERSION?"Устаревшая статистика":"";
          return `<tr data-report="${i}" data-verdict="${verdict}">
            <td><span class="map-label ${coverClass(r.map_name)}">${esc(r.map_name||"Карта неизвестна")}</span></td>
            <td><b>${esc(r.player_name||"Игрок")}</b><small>${esc(r.role_used||"")}</small></td>
            <td><strong>${known?r.wins+" : "+r.losses:"—"}</strong></td>
            <td><b>${verdict}</b>${status?`<small class="archive-warning">${status}</small>`:""}</td>
            <td>${day}</td><td>${r.incomplete?"—":value(r.rating)}</td>
            <td><details><summary>Статистика</summary>
              <small>K/D ${value(r.kd)} · ADR ${historyADR(r)}${r.adr_status==="partial"?" (частично)":""}</small>
              <small>Первые дуэли ${value(r.openings)}/${value(r.attempts)}</small>
              ${r.source_available?"<button data-repeat>Импорт заново</button>":"<small>DEM недоступна</small>"}
              <button data-delete-report>Удалить</button></details></td>
            <td><button data-match="${esc(r.match_id)}" data-player="${esc(r.steamid)}">Открыть</button></td></tr>`;
        }).join("")}</tbody></table></div>` + transferPanel()
    );
  }
  document.addEventListener("click",e=>{
    if(e.target.id!=="archive-clear")return;
    for(const el of all("#historyList .archive-tools select"))el.selectedIndex=0;
    q("#ti-search").value="";
    for(const id of ["#sortReports","#ti-search"])q(id).dispatchEvent(new Event("input",{bubbles:true}));
  });
  const topics={principle:"Принцип",role:"Роль",concept:"Концепция",map:"Карта",position:"Позиция",situation:"Ситуация",recommendation:"Рекомендация"};
  const kinds={general:"Общие знания",observation:"Личное наблюдение",hypothesis:"Гипотеза",fact:"Событие DEM"};
  let filterCaptain=false;

  const catalogueCategory=k=>k==="contact"?"Контакт":k==="round_context"?"Контекст раунда":"Другая ситуация";
  function captainClock(report,event) {
    const rounds=report?.rounds?.filter(r=>r.round===event.round);
    if(rounds?.length!==1 || !Number.isSafeInteger(event.tick) || replayLiveTick(rounds[0])==null)
      return "время неизвестно";
    const time=roundTimeLabel(report,event.round,event.tick);
    return time==="—"?"время неизвестно":time;
  }
  function captainCard(c,current,sid) {
    const e=c.event,anchor=c.contact,stale=c.status==="stale";
    // Only use the open report's clock for the same revision, event and participant.
    const linked=!stale && c.status==="check" && c.revision && current && current.steamid===sid &&
      reportRevisions.get(current)===c.revision && current.match_id===anchor?.match_id &&
      e?.player===sid && e.index===anchor.index && e.round===anchor.round && e.tick===anchor.tick &&
      coachEvent(e);
    const clock=linked?captainClock(current,e):"время неизвестно";
    const fact=c.kind==="fact";
    const title=stale&&fact?"Контакт не подтверждён":c.title;
    const kind=stale&&fact?"Архивная запись":kinds[c.kind]||"Локальная запись";
    const context=[topics[c.category],c.map_name,roleNames[c.role]||c.role,c.position,c.situation].filter(Boolean).join(" · ");
    const source=anchor?"Событие в локальном отчёте DEM":c.id?.startsWith("method-")?"Встроенная методика":c.source||"Не указан";
    const status=stale?note("Отчёт изменился. Связь с событием не подтверждена."):
      e?row(`<b title="Время с конца закупки">Раунд ${esc(e.round)} · ${esc(clock)}</b>`,
        ...["2D","3D"].map(mode=>`<button data-card="${esc(c.id)}" data-match-id="${esc(anchor.match_id)}" data-round="${Number(e.round)}" data-tick="${Number(e.tick)}" data-mode="${mode}">Проверить · ${mode}</button>`),"<output></output>"):
      c.chunk_id?row(`<button data-card="${esc(c.id)}">Показать исходный фрагмент</button>`,"<output></output>"):
      c.reference?row(`<button data-card="${esc(c.id)}">Сверить эпизод каталога</button>`,"<output></output>"):"";
    const scope=c.id?.startsWith("method-")?"Методика":c.steamid===""?"Общая карточка":
      sid && c.steamid===sid?"Карточка игрока":"";
    return box(title,`<div class="cap-tags"><span class="cap-kind" data-fact="${fact&&!stale}">${esc(kind)}</span><span>${scope}</span></div>`+note(context)+
      (c.note&&!fact?"<p>"+esc(c.note)+"</p>":"")+note("Источник · "+source)+
      (anchor&&!stale?note(fact?"При открытии событие проверяется заново.":"Привязка к событию не подтверждает вывод автора."):"")+status);
  }
  function captainPanel(episodes) {
    const sid=String(analysis?.steamid||"");
    const options=obj=>Object.entries(obj).map(([v,n])=>`<option value="${v}">${n}</option>`).join("");
    const contacts=(analysis?.kills||[]).map((k,i)=>[k,i]).filter(([k])=>[String(k.attacker),String(k.victim)].includes(sid));
    const filters = row('<input name="q" aria-label="Поиск карточек" placeholder="Поиск по тексту и источнику" maxlength="160">',
      '<select name="kind" aria-label="Вид карточки"><option value="">Все виды</option>'+options(kinds)+'</select>',
      '<select name="category" aria-label="Тема карточки"><option value="">Все темы</option>'+options(topics)+'</select>')+
      row(...["Карта","Роль","Позиция","Ситуация"].map((n,i)=>`<input name="${["map_name","role","position","situation"][i]}" placeholder="${n}" maxlength="100">`),
          '<button>Найти</button><button type="button" id="cap-reset">Сбросить</button>');
    const contactOptions=contacts.map(([k,i])=>`<option value="${i}">Раунд ${Number(k.round)} · ${captainClock(analysis,k)} · ${String(k.attacker)===sid?"Фраг":"Гибель"} · ${esc(k.weapon||"оружие неизвестно")} · №${i+1}</option>`).join("");
    const sources=episodes.map((e,i)=>`<option value="${esc(e.episode_id)}">${esc(e.map)} · R${Number(e.round)} · ${catalogueCategory(e.kind)} · №${i+1}</option>`).join("");
    const player=analysis?.players?.[sid]?.name||analysis?.player_name||"Игрок из отчёта";
    return box("Карточки капитана",
      `<div class="cap-context"><strong>${sid?esc(player):"Общие карточки"}</strong><span>${sid?"Записи игрока и общие материалы":"Открой отчёт из истории для личных записей"}</span></div>`+
      note("Хранятся локально. Заметки не передаются AI. DEM подтверждает событие, а не вывод автора.")+
      '<form id="cap-filter">'+filters+'</form><details id="cap-editor"><summary>Добавить карточку</summary><form id="cap-create">'+
      '<div data-scope role="status"></div>'+
      row('<select name="kind" aria-label="Вид новой карточки">'+options(kinds)+'</select>','<select name="category" aria-label="Тема новой карточки">'+options(topics)+'</select>',
          '<input name="title" placeholder="Заголовок" maxlength="180" required>')+
      row(...["Карта","Роль","Позиция","Ситуация"].map((n,i)=>`<input name="${["map_name","role","position","situation"][i]}" placeholder="${n}" maxlength="120">`))+
      row('<input name="source" placeholder="Источник · название или раздел" maxlength="180">',
          '<select name="contact"><option value="">Контакт открытого игрока</option>'+contactOptions+'</select>',
          '<select name="episode_id"><option value="">Эпизод каталога</option>'+sources+'</select>')+
      row('<input id="cap-words" placeholder="Поиск по локальным транскриптам"><button type="button" id="cap-transcripts">Найти источник</button><select name="chunk_id"><option value="">Фрагмент методики</option></select>')+
      note("Выбери один источник. Для события DEM заголовок и факт берутся только из отчёта. Свои выводы сохраняй отдельной гипотезой.")+
      '<textarea name="note" placeholder="Текст или рекомендация" maxlength="2000"></textarea><button>Сохранить локально</button><output></output></form></details><div id="cap-results" aria-live="polite"></div>');
  }
  function mountCaptain(){
    const filter=q("#cap-filter"),form=q("#cap-create"),out=q("#cap-results"),current=analysis,sid=String(current?.steamid||"");
    if(filterCaptain && current) filter.elements.map_name.value=current.map_name;
    filterCaptain=false;
    let seq=0;
    async function search(offset=0){
      const params=new URLSearchParams(new FormData(filter)),request=++seq;
      params.set("steamid",sid);params.set("offset",offset);
      try {
        const {items,total}=await api("/api/captain?"+params);
        if(request!==seq||!out.isConnected)return;
        out.innerHTML=total?note("Найдено · "+total)+grid(...items.map(c=>captainCard(c,current,sid)))+
          row(offset?'<button data-offset="'+(offset-40)+'">Назад</button>':"",offset+40<total?'<button data-offset="'+(offset+40)+'">Дальше</button>':""):
          note("Нет совпадений. Измени запрос или сбрось фильтры.");
      }catch(err){if(request===seq)out.textContent=err.message}
    }
    filter.onsubmit=e=>{e.preventDefault();search()};
    q("#cap-reset").onclick=()=>{filter.reset();search()};
    q("#cap-transcripts").onclick=async()=>{
      const sel=form.elements.chunk_id;
      sel.replaceChildren(new Option("Фрагмент методики",""));
      try{
        const {matches}=await api("/api/coach-library/search",{method:"POST",body:{query:q("#cap-words").value,limit:8}});
        for(const m of matches)sel.add(new Option(m.title+" · "+m.text.slice(0,90),m.chunk_id));
        form.querySelector("output").textContent=matches.length?"Выбери фрагмент списка":"Ничего не найдено";
      }catch(err){form.querySelector("output").textContent=err.message}
    };
    const shared=(kind,contact)=>kind==="general"&&!contact;
    const scope=form.querySelector("[data-scope]");
    function showScope(){
      const fact=form.elements.kind.value==="fact";
      const common=shared(form.elements.kind.value,form.elements.contact.value);
      scope.dataset.scope=common?"common":"player";
      scope.textContent=common?"Общая запись · видна при выборе любого игрока в этой базе":
        !sid?"Для личной записи открой отчёт игрока":
        fact&&!form.elements.contact.value?"Выбери контакт из отчёта для подтверждения события":
        "Запись игрока · "+(current.players?.[sid]?.name||current.player_name||"открытый отчёт");
    }
    form.elements.contact.onchange=showScope;
    showScope();
    form.elements.kind.onchange=()=>{
      showScope();
      const fact=form.elements.kind.value==="fact";
      form.elements.note.disabled=form.elements.title.disabled=fact;
    };
    form.onsubmit=async ev=>{
      ev.preventDefault();
      const body=Object.fromEntries(new FormData(form)),message=form.querySelector("output");
      const k=body.contact!==""?current?.kills[Number(body.contact)]:null;
      body.contact=k?{index:Number(body.contact),match_id:current.match_id,round:k.round,tick:k.tick}:null;
      body.steamid=shared(body.kind,k)?"":sid;
      if(body.kind==="fact")body.title="DEM";
      if(body.kind!=="general" && !sid){message.textContent="Открой отчёт игрока.";return}
      try {
        await api("/api/captain",{method:"POST",body});
        form.reset();form.elements.kind.onchange();filter.reset();message.textContent="Сохранено локально";search();
      }catch(err){message.textContent=err.message}
    };
    out.onclick=async ev=>{
      const btn=ev.target.closest("button");if(!btn)return;
      if(btn.hasAttribute("data-offset"))return search(Number(btn.dataset.offset));
      if(!btn.dataset.card)return;
      const message=btn.parentElement.querySelector("output");
      const signal=nextIntent(),release=busyUntilChange(signal,btn);
      try{
        const data=await api("/api/captain/"+encodeURIComponent(btn.dataset.card)+"/source?steamid="+encodeURIComponent(sid),{signal});
        if(signal.aborted||!btn.isConnected||current!==analysis||active!=="knowledge")return;
        if(data.chunk){
          const c=data.chunk;
          message.textContent=c.title+" · "+(c.end_seconds>c.start_seconds?c.start_seconds+"–"+c.end_seconds+" с":"без метки времени")+" · "+c.text;
          return;
        }
        if(data.reference){
          const ref=data.reference;
          message.textContent=ref.map+" · Раунд "+ref.round+" · "+catalogueCategory(ref.type)+" · "+ref.source+" · время неизвестно";return;
        }
        const {report,event:e}=data;
        if(String(selected)!==sid||e.player!==sid)throw Error("Игрок изменился");
        if(e.round!==Number(btn.dataset.round)||e.tick!==Number(btn.dataset.tick))throw Error("Эпизод изменился");
        const file=analysisFiles.get(current);
        if(file&&current.match_id===report.match_id)analysisFiles.set(report,file);
        installReport(report,btn.dataset.matchId,sid);renderAnalysis();
        if(btn.dataset.mode==="2D")await jump2D(e,sid,true);else coach3D(e.round,e.tick);
      }catch(err){if(!signal.aborted&&btn.isConnected)message.textContent=err.message}finally{if(!signal.aborted)release()}
    };
    search();
  }
  async function library(catalog, valid=()=>true) {
    if(!captainAllowed)return;
    const rows=catalog||[];
    const notes = await api("/api/pro-knowledge/notes").catch(() => null);
    if(!valid()||active!=="knowledge")return;
    const maps=[...new Set(rows.map(r=>r.map).filter(Boolean))].sort();
    const editor = (id) =>
      !notes
        ? note("Личные заметки недоступны")
        : `<details><summary>Личная заметка</summary><select>
      ${Object.entries({ hypothesis: "Гипотеза", observation: "Наблюдение", principle: "Принцип" })
        .map(([v, n]) => `<option value="${v}" ${notes[id]?.category === v ? "selected" : ""}>${n}</option>`)
        .join("")}</select>
      <textarea maxlength="2000">${esc(notes[id]?.note || "")}</textarea>
      <button data-annotate="${esc(id)}">Сохранить</button><output></output></details>`;
    const category=catalogueCategory;
    const situation=r=>{
      const source=r.origin==="player_analysis"?"Личный анализ":r.origin==="library_import"?"Импорт библиотеки":"Источник не классифицирован";
      const evidence=r.kind==="contact"
        ? [r.attacker||"Игрок неизвестен",r.weapon||"Оружие неизвестно",r.victim||"Цель неизвестна"]
        : [r.duration_seconds==null?null:r.duration_seconds+" с",r.kills==null?null:"Фраги · "+r.kills,r.grenades==null?null:"Гранаты · "+r.grenades];
      const label=r.provenance?.label||"Происхождение не подтверждено";
      const proof=r.provenance?.sha256?note("Права заявлены пользователем · профессиональный статус не проверен · "+
        (r.provenance.quality==="limited"?"данные ограничены":"разобрано")+" · Контрольная сумма сохранена"):"";
      return `<div class="evidence" data-map-name="${esc(r.map||"")}" data-topic="${esc(r.kind||"")}">
        <div class="map-label ${coverClass(r.map)}">${esc(r.map||"Карта неизвестна")} · R${esc(r.round??"—")}</div>
        <small>${source}</small><h2>${esc(category(r.kind))}</h2>
        ${esc([r.team,...evidence].filter(Boolean).join(" · "))}
        ${note("Источник · "+label+" · Время раунда неизвестно")}${proof}${editor(r.episode_id)}</div>`;
    };
    q("#ti-knowledge").innerHTML = metrics({
      "Ситуации · до 100":catalog?rows.length:null,
      "Карт в выборке":catalog?maps.length:null,
      "С хешем источника":catalog?rows.filter(r=>r.provenance?.sha256).length:null,
      "С заметкой":catalog&&notes?rows.filter(r=>notes[r.episode_id]?.note).length:null
    }) + '<div class="aq-library">'+captainPanel(rows) + box(
      "Каталог ситуаций",
      row(
        '<input id="ti-query" type="search" placeholder="Карта, ситуация, команда" aria-label="Поиск ситуаций">',
        `<select id="ti-library-kind" aria-label="Тип ситуации"><option value="">Все категории</option>${[...new Set(rows.map((r) => r.kind).filter(Boolean))].map((k) => `<option value="${esc(k)}">${esc(category(k))}</option>`).join("")}</select>`,
        `<select id="ti-library-map" aria-label="Карта каталога"><option value="">Все карты</option>${maps.map(k=>`<option>${esc(k)}</option>`).join("")}</select>`,
        "<button data-library>Источники</button>",
      ) +
        '<output id="ti-found" aria-live="polite"></output>'+
        (!catalog ? note("Каталог недоступен. Обнови страницу базы.") : !rows.length
          ? `<div class="library-empty"><strong>Соберите библиотеку тактик</strong><p>Добавьте демки через источники. Для каждого эпизода можно сохранить наблюдение, гипотезу или принцип.</p><button data-library>Открыть источники</button></div>`
          : "") +
        grid(...rows.map(situation)),
    )+"</div>";
    filterCatalog();
    mountCaptain();
  }
  function filterCatalog(){
    const rows=all("#ti-knowledge [data-topic]");
    const term=q("#ti-query").value.trim().toLowerCase(),kind=q("#ti-library-kind").value,map=q("#ti-library-map").value;
    let count=0;
    for(const r of rows){
      r.hidden=!r.textContent.toLowerCase().includes(term)||!!kind&&r.dataset.topic!==kind||!!map&&r.dataset.mapName!==map;
      if(!r.hidden)count++;
    }
    q("#ti-found").textContent=rows.length?(count?"Показано · "+count+" из "+rows.length:"Нет совпадений"):"";
  }
  // Only compare first imports in this player's exact map, role and side.
  function openingSample(data,report,revision,side,wins,total){
    if(!revision||data?.steamid!==report.steamid||!data.groups?.some(g=>
       g.map===report.map_name&&g.role===report.role_used))return null;
    const valid=r=>{
      const pair=r?.first?.[side],other=r?.first?.[side==="CT"?"T":"CT"];
      const counts=v=>Array.isArray(v)&&v.length===2&&v.every(Number.isSafeInteger)&&v[0]>=0&&v[0]<=v[1];
      return r?.steamid===data.steamid&&r.map_name===report.map_name&&r.role_used===report.role_used&&
        Number.isSafeInteger(r.seen)&&r.seen>0&&/^[a-f0-9]{64}$/.test(r.revision)&&
        counts(pair)&&counts(other)&&pair[1]>0&&r.opportunities?.[side]?.opening_loss===pair[1]&&
        pair[0]+other[0]===r.openings&&pair[1]+other[1]===r.attempts;
    };
    const base=data.matches?.[report.match_id];
    if(!valid(base)||base.match_id!==report.match_id||base.revision!==revision||
       base.first[side][0]!==wins||base.first[side][1]!==total)return null;
    const result={wins:0,total:0,matches:0};
    for(const [id,r] of Object.entries(data.matches)){
      if(!valid(r)||r.match_id!==id||r.seen<=base.seen||r.revision===revision)continue;
      result.wins+=r.first[side][0];
      result.total+=r.first[side][1];
      result.matches++;
    }
    return result;
  }

  function sessionTasks(){
    const a=analysis,plan=a.local_coach,tasks=[];
    if(a.analysis_version!==REPORT_VERSION||a.steamid!==selected||plan?.partial!==false||
       !Array.isArray(a.rounds)||!Array.isArray(a.kills)||!Array.isArray(plan.duel_indices)||
       !Array.isArray(plan.uncertain_rounds)||a.timeline?.unavailable||a.timeline?.status==="partial")return tasks;
    const pick=coachPicks(coachMoments())[0];
    if(pick){
      const lesson=coachLesson(pick);
      tasks.push({title:lesson.title,fact:lesson.fact,action:lesson.action,drill:lesson.drill,
        round:pick.event.round,tick:lesson.links[0][1],side:pick.side});
    }
    const o=a.personal_stats?.opening;
    if(!o||plan.uncertain_rounds.length)return tasks;
    const {openings}=duelEvents(a.rounds);
    const own=openings.filter(k=>k.attacker===selected||k.victim===selected);
    if(!own.length||own.length!==o.attempts||count(own,k=>k.attacker===selected)!==o.wins||
       own.some(k=>openings.filter(x=>x.round===k.round).length!==1||
         a.rounds.find(r=>r.round===k.round)?.player_side!==(k.attacker===selected?k.attacker_side:k.victim_side)))return tasks;
    const sides=["CT","T"].map(side=>{
      const rows=own.filter(k=>(k.attacker===selected?k.attacker_side:k.victim_side)===side);
      return {side,rows,total:rows.length,wins:count(rows,k=>k.attacker===selected)};
    }).filter(x=>x.total>=2).sort((x,y)=>(y.total-y.wins)-(x.total-x.wins)||y.total-x.total);
    if(!sides.length)return tasks;
    const {side,rows,total,wins}=sides[0],event=rows.find(k=>k.victim===selected)||rows[0];
    tasks.push({title:"Первые дуэли за "+side,side,total,wins,round:event.round,tick:event.tick,
      fact:"Ты выиграл "+wins+" из "+total+" первых дуэлей за "+side+". В этом раунде "+(wins===total?"первый фраг твой.":"ты погиб первым."),
      action:"С напарником повтори этот первый контакт на той же карте за "+side+". Сыграйте пять дуэлей с тех же позиций. Затем поменяйтесь сторонами и повторите серию.",
      drill:"Запиши, сколько раз за "+side+" ты сделал первый фраг. В матчах учитываем только дуэли, в которых ты участвовал."});
    return tasks;
  }

  function openingGoal(){
    const host=q("#openingGoal");
    host.replaceChildren();
    if(!analysis||analysis.steamid!==selected)return;
    const task=sessionTasks().find(t=>t.total);
    if(!task)return;
    const {side,total,wins}=task;
    const next=openingSample(series,analysis,reportRevisions.get(analysis),side,wins,total);
    const target=wins===total?"Сохрани долю побед":"Повысь долю побед";
    const status=!next?"Нет сверенной базы в истории для этой версии отчёта.":
      next.matches<2||next.total<total?"Выборка ещё не собрана.":
      next.wins*total>wins*next.total?"Доля побед выросла.":
      next.wins*total===wins*next.total?"Доля побед осталась прежней.":"Доля побед снизилась.";
    host.innerHTML=`<article class="aq-opening"><small>${esc(analysis.map_name)} · ${esc(roleNames[analysis.role_used]||"роль не определена")} · ${side}</small>
      <h2>${task.title}</h2>
      <div><span>Выиграно в матче <b>${wins} / ${total}</b></span>
      <span>В следующих матчах <b>${next?.matches?next.wins+" / "+next.total:"—"}</b></span></div>
      <p>${target} за ${side} на той же карте и роли. Для сравнения нужно минимум два следующих матча и не меньше ${total} первых дуэлей суммарно.</p>
      <strong>${status}</strong>
      ${note("В текущей выборке учитываем порядок первого импорта, а не дату игры. Матчи без дуэлей за эту сторону пропускаем."+(next?" Учтено матчей · "+next.matches:""))}
      ${go("training","К упражнению")}</article>`;
  }
  function plan() {
    if (seriesError) return note(seriesError) + "<button data-reload-series>Повторить</button>";
    if (!series || series.steamid !== selected) return note("Читаю историю занятий…");
    const group = currentGroup();
    const rate = value => value.total ? value.hits+"/"+value.total+" · матчей "+value.matches : "нет наблюдений";
    const tasks = (group?.plans || []).map((p,i)=>{
      const why = p.baseline.affected+" из "+p.baseline.matches+" сопоставимых матчей с событием. Отправная точка · "+rate(p.baseline);
      const links = p.proofs.map(e=>{
        const r = series.matches[e.match_id];
        return row("<b>Анализ "+new Date(r.analyzed_at*1000).toLocaleString("ru")+" · R"+e.round+"</b>",proofButtons(r,e),"<output></output>");
      }).join("");
      return box((i+1)+". "+p.goal+" · "+p.side+" · "+p.minutes+" мин",
        note(why)+links+"<p>"+esc(p.exercise)+"</p>"+note("Критерий · снизить долю «"+p.metric+"».")+
        (p.done ? note("Занятие отмечено в истории.") : row('<button data-complete-drill="'+esc(p.id)+'" data-snapshot="'+esc(p.snapshot)+'" data-pending="'+Number(p.pending)+'">'+(p.pending?"Эпизоды не проверены · проверить оба":"Отметить выполнение")+'</button>',"<output></output>")));
    });
    const ratio=(name,v,tone)=>v.total?
      `<div class="ti-bar"><span>${name}</span><i style="--fill:${pct(v.hits,v.total)}%;--tone:var(--${tone})"></i><b>${esc(rate(v))}</b></div>`:note(name+" · нет наблюдений");
    const history = series.history.map((p,index)=>{
      const verdict = p.after.matches<2 ? "Для оценки нужны два новых сопоставимых матча." :
        p.after.lower ? "Доля ниже исходной." : "Снижения доли пока нет.";
      return (index?"<details>":"<details open>")+"<summary>"+esc(new Date(p.completed*1000).toLocaleString("ru")+" · "+p.map+" · "+p.role+" · "+p.side+" · "+p.goal)+"</summary>"+
        note(p.verified_pair?"Два эпизода сверены при отметке.":"Архивная отметка без подтверждения пары эпизодов.")+note(p.exercise+" · "+p.minutes+" мин")+note(p.metric)+ratio("До",p.baseline,"orange")+ratio("После",p.after,"blue")+note(verdict)+"</details>";
    }).join("");
    return box("План по серии матчей",row(group ? groupSelect(group) : "",go("performance"),"<button data-reload-series>Обновить</button>")+
      note("Порядок по числу разных матчей. Повтор события даёт тему для проверки, но не доказывает ошибку. Эпизоды из сводок проверяются при открытии.")+
      (tasks.length ? grid(...tasks) : note("Для плана нужны одинаковые наблюдения в двух матчах на одной карте, роли и стороне.")))+
      box("История занятий игрока",note("До 50 последних отметок. После занятия учитываются впервые добавленные матчи из текущей выборки динамики. Это дата импорта, а не игры. Повторный импорт исключён. Изменение доли не доказывает эффект тренировки.")+(history||note("Пока нет отметок.")));
  }
  async function completeDrill(button){
    const current=analysis,sid=selected;
    button.disabled=true;
    try {
      const verify=button.dataset.pending==="1";
      const query=new URLSearchParams({snapshot:button.dataset.snapshot,verify_only:verify});
      await api("/api/development/"+encodeURIComponent(sid)+"/complete/"+button.dataset.completeDrill+"?"+query,{method:"POST"});
      if(verify){
        button.dataset.pending="0";
        button.textContent="Оба эпизода проверены · отметить выполнение";
        button.parentElement.querySelector("output").textContent="";
        button.disabled=false;
        return;
      }
      if(current===analysis && selected===sid) loadSeries();
    } catch (e) {
      button.disabled=false;
      button.parentElement.querySelector("output").textContent=e.message;
    }
  }
  const sessionWeeks=new WeakMap();
  function weekScope(){
    if(!analysis||analysis.steamid!==selected)return null;
    const revision=reportRevisions.get(analysis);
    if(!sessionWeeks.has(analysis))sessionWeeks.set(analysis,new Map());
    return {key:"aq-week-v2-"+JSON.stringify([revision,analysis.role_used]),
      memory:revision?null:sessionWeeks.get(analysis)};
  }
  function weeklyPlan() {
    const scope=weekScope();
    if(!scope)return "";
    const {key,memory}=scope;
    const tasks = all("#trainingPlan .priority-item")
      .map((x) => x.querySelector("b")?.textContent)
      .filter(Boolean);
    if (!selected) return "";
    const today = new Date(),
      monday = new Date(today);
    monday.setDate(today.getDate() - ((today.getDay() + 6) % 7));
    const id = key + "-" + monday.toDateString();
    function completed(storageKey) {
      try {
        const entries = memory?memory.get(storageKey):JSON.parse(localStorage.getItem(storageKey) || "[]");
        if (Array.isArray(entries))
          return [...new Set(entries.filter((x) => typeof x === "string" && /^[0-6]-.+/.test(x) && x.slice(2)!=="Сначала собрать базовую выборку"))];
      } catch {}
      return [];
    }
    const done = completed(id);
    const weeks = [];
    for (let i = 5; i >= 0; i--) {
      const start = new Date(monday);
      start.setDate(start.getDate() - 7 * i);
      const completedTasks = completed(key + "-" + start.toDateString());
      if (completedTasks.length) weeks.push([start.toLocaleDateString("ru"), completedTasks.length]);
    }
    const list = !tasks.length?[]:["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"].map((day, i) => {
      const title = tasks[i % tasks.length],
        value = i + "-" + title;
      return `<label><input type="checkbox" data-plan="${esc(id)}" value="${esc(value)}" ${done.includes(value) ? "checked" : ""}> ${day} · ${esc(title)}</label>`;
    });
    return grid(
      box(
        "Неделя с " + monday.toLocaleDateString("ru"),
        (list.length?row(
          ring(list.filter((_, i) => done.includes(i + "-" + tasks[i % tasks.length])).length, 7),
          `<div class="ti-week">${list.join("")}</div>`,
        ):note("Для недельного плана нужны упражнения из отчёта.")) + note("Отметь дни, когда выполнил задание. Доля отмеченных дней не измеряет навык. "+(memory?"Отметки только до закрытия отчёта.":"Отметки хранятся на устройстве для этой версии отчёта.")),
      ),
      box(
        "Самооценка · отметки за 6 недель",
        (weeks.length > 1
          ? chart(
              weeks.map(([, v]) => v),
              "blue",
            )
          : "") +
          (weeks.length?bars(weeks, "blue"):note("Нет отметок за этот период.")) +
          note("Последние шесть недель для этой версии отчёта. Показаны недели с отметками.") +
          (done.length
            ? `<details><summary>Эта неделя · ${done.length}</summary><ul>${done.map((v) => "<li>" + esc(v.slice(2)) + "</li>").join("")}</ul></details>`
            : "") +
          go("performance", "Динамика игры"),
      ),
    );
  }
  function slot(name) {
    let host = q("#ti-" + name);
    if (!host) {
      host = document.createElement("div");
      host.id = "ti-" + name;
      const parent = q("#page-" + name);
      const anchor = name==="coach"?parent.querySelector("#coachBtn")?.closest(".card"):parent.querySelector(".intro,.aim-main-head");
      if (name==="goals"||name==="training")parent.append(host);
      else if (anchor) anchor.after(host);
      else parent.prepend(host);
    }
    return host;
  }
  const views = {
    review: overview,
    performance: development,
    profile,
    economy,
    weapons: weaponView,
    utility,
    tactical: tactics,
    coach,
    training: plan,
    goals: plan,
  };
  function route(name) {
    if (name === "knowledge" && !captainAllowed) return;
    // Discard personal text and detach outstanding searches on leaving the workspace.
    if(active==="knowledge" && name!==active)q("#ti-knowledge")?.replaceChildren();
    if (active !== name) q("#page-" + name).scrollTop = 0;
    active = name;
    if (name === "replay" || name === "3d") {
      const page = q("#page-" + name);
      page.querySelector("[data-timeline-alert]")?.remove();
      if (analysis?.timeline?.unavailable === "telemetry_sidecar")
        page.insertAdjacentHTML("afterbegin", '<div data-timeline-alert>' + timelineWarning(analysis) + '</div>');
    }
    q("#close3d").hidden = name !== "3d";
    const map = String(analysis?.map_name || "").replace(/^de_/, "");
    const player = analysis?.players?.[selected]?.name || analysis?.player_name;
    q("#ti-context").innerHTML =
      `<strong>${esc(labels[name] || name)}</strong>` +
      (map ? `<span class="ti-map-tag">${esc(map)}</span><span class="ti-focus-name">${esc(player || "")}</span>` : "");
    shortcuts.innerHTML = analysis ? ["review","episodes","replay","3d"]
      .map(key => `<button data-go="${key}" aria-pressed="${name===key}">${esc(labels[key])}</button>`).join("") : "";
    for (const b of all("#nav button"))
      b.setAttribute("aria-current", b.dataset.page === name ? "page" : "false");
    if(name==="goals")openingGoal();
    if (name === "training" || name === "goals") {
      const intro = q("#page-" + name + " .intro");
      if (!intro.querySelector("[data-go]"))
        intro.insertAdjacentHTML("beforeend", go(name === "training" ? "goals" : "training"));
    }
    if (name === "knowledge")
      slot(name).innerHTML = go("history") + " <button data-library>Captain Knowledge · источники</button>";
    if(name==="coach"){
      q("#coachPlayer").parentElement.className="coach-free map-label "+coverClass(analysis?.map_name);
      q("#coachPlayer").textContent=analysis?
        [analysis.player_name,analysis.map_name?.replace(/^de_/,"").toUpperCase()].filter(Boolean).join(" · ") || "Разбор матча":"Разбор матча";
      const incomplete=analysis&&(analysis.timeline?.status==="partial"||analysis.timeline?.diagnostics?.skipped||
        analysis.timeline?.unavailable||analysis.local_coach?.uncertain_rounds?.length||analysis.local_coach?.partial);
      const warning=incomplete?timelineWarning(analysis):"";
      q("#coachCoverage").innerHTML=incomplete?
        "Запись неполная. Учитываем только подтверждённые события."+
        (warning?"<details><summary>Что пропущено</summary>"+warning+"</details>":""):"";
    }
    if(name==="coach" || name==="settings")roleSettings.innerHTML=analysis?roleControls():"";
    if (!views[name]) return;
    const host = slot(name);
    host.innerHTML = analysis
      ? views[name]()
      : ["profile", "weapons", "utility", "economy"].includes(name)
        ? box(names[name], note("Открой отчёт или импортируй DEM.") + go("history"))
        : "";
    if (name === "tactical" && analysis) tacticalMap(analysis);
  }
  function refresh() {
    if (!analysis) return;
    if (loaded !== analysis) {
      loaded = analysis;
      roleSettings.replaceChildren();
      q("#coachQuery").value = "";
      q("#coachOutput").textContent = "Выбери «Начать без AI», чтобы увидеть разбор и открыть нужный момент в 2D или 3D.";
      q("#coachState").textContent = "AI не запущен";
      mapScope = roleScope = weaponScope = utilityScope = "";
      loadSeries();
      q("#matchBadge").textContent = analysis.map_name + " · " + analysis.rounds.length + " раундов";
      mapData = null;
      document.documentElement.style.removeProperty("--ti-radar");
      const current = analysis;
      api("/api/maps/" + encodeURIComponent(current.map_name))
        .then((data) => {
          if (current !== analysis) return;
          mapData = data;
          document.documentElement.style.setProperty("--ti-radar", 'url("' + data.image + '")');
          if (["review", "utility"].includes(active)) route(active);
          for (const node of all(".ti-preview[data-tick]")) {
            node.outerHTML = preview({ round: Number(node.dataset.round), tick: Number(node.dataset.tick) });
          }
        })
        .catch(() => {
          if (current === analysis) mapData = null;
        });
      api("/api/analyses")
        .then((rows) => {
          if (current !== analysis) return;
          archive = rows;
          if (["profile", "performance"].includes(active)) route(active);
        })
        .catch(() => {
          if (current !== analysis) return;
          archive = [];
        });
    }
    route(active);
  }
  document.addEventListener("click", (e) => {
    const b = e.target.closest("button");
    if (!b) return;
    if (b.dataset.scopeKind && b.dataset.scopeKind === active && analysis) {
      if (active==="weapons") weaponScope=b.dataset.choice;
      else if (active==="utility") utilityScope=b.dataset.choice;
      else return;
      route(active);
      all("#ti-"+active+" [data-choice]").find(x=>x.dataset.choice===b.dataset.choice)?.focus({preventScroll:true});
      return;
    }
    if (b.dataset.pattern && active==="tactical") {
      const select=q("#ti-kind");
      if (!select) return;
      select.value=b.dataset.pattern;
      select.dispatchEvent(new Event("input",{bubbles:true}));
      select.scrollIntoView({block:"center"});
      select.focus({preventScroll:true});
      return;
    }
    if (b.id === "ti-refresh-tactics") return tacticalMap(analysis, true);
    if (b.dataset.plant && captainAllowed) return comparePlant(b);
    if (b.dataset.proof) return replayProof(b);
    if (b.dataset.bundle) return transfer(b);
    if (b.dataset.completeDrill) return completeDrill(b);
    if (b.hasAttribute("data-reload-series")) {
      loadSeries();
      route(active);
      return;
    }
    if (b.matches("[data-repeat],[data-delete-report]")) {
      const open = b.closest("tr").querySelector("[data-match]");
      const report = historyRows.find(
        (r) => r.match_id === open.dataset.match && r.steamid === open.dataset.player,
      );
      if (!report) return;
      if (b.hasAttribute("data-repeat")) {
        q("#ti-open").click();
        q("#demoPath").value = report.source_path;
        q("#scanBtn").click();
        return;
      }
      if (
        confirm(
          "Удалить анализ " + report.map_name + " · " + report.player_name + "? Исходный файл останется.",
        )
      ) {
        api(
          "/api/analyses/" + encodeURIComponent(report.match_id) + "/" + encodeURIComponent(report.steamid),
          { method: "DELETE", revision: report.revision??null },
        )
          .then(() => loadHistory())
          .catch((e) => alert(e.message));
      }
    }
    if (b.dataset.annotate) {
      const host = b.closest("details"),
        out = host.querySelector("output");
      api("/api/pro-knowledge/notes", {
        method: "POST",
        body: {
          id: b.dataset.annotate,
          category: host.querySelector("select").value,
          note: host.querySelector("textarea").value,
        },
      })
        .then(() => (out.textContent = "Сохранено локально. Обнови базу для пересчёта заметок."))
        .catch((e) => (out.textContent = e.message));
    }
    if (b.dataset.localStep !== undefined) {
      const step=verifiedStep(Number(b.dataset.localStep));
      if(!step)return;
      if(b.dataset.spatial)coach3D(step.round,step.tick);
      else jump2D(step,step.player,true);
      return;
    }
    if (b.hasAttribute("data-browser-copy"))return saveBrowserCopy(b);
    if (b.dataset.tactic !== undefined) {
      const e = analysis.tactical_episodes[Number(b.dataset.tactic)];
      if (!e || String(e.player) !== String(selected)) return;
      if (b.dataset.spatial) openRoundReplay(e.tick, e.round, e.player, e);
      else jump2D(e, e.player, true);
      return;
    }
    if (b.dataset.decision) jump2D(analysis.decisions[b.dataset.decision]);
    if (b.dataset.film)
      openRoundReplay(analysis.decisions[b.dataset.film].tick, analysis.decisions[b.dataset.film].round);
    if (b.dataset.go) page(b.dataset.go);
    if (b.dataset.jump) {
      showRound(Number(b.dataset.jump));
      page("replay");
    }
    if (b.hasAttribute("data-captain-context")) {filterCaptain=true;page("knowledge");return;}
    if (b.hasAttribute("data-library")) q("#ck-launch")?.click();
  });
  document.addEventListener("input", (e) => {
    if (e.target.id === "sortReports") {
      const field = e.target.value,
        rows = all("[data-report]");
      const value = (r) => historyRows[r.dataset.report]?.[field] ?? -Infinity;
      rows.sort((a, b) => value(b) - value(a));
      for (const row of rows) row.parentElement.append(row);
    }
    if (e.target.dataset.scope) {
      const group = series?.groups[Number(e.target.value)];
      if (!group) return;
      mapScope = group.map;
      roleScope = group.role;
      route(active);
    }
    if (e.target.id === "buySide")
      for (const a of all("[data-econ]")) a.hidden = !!e.target.value && a.dataset.econ !== e.target.value;
    if (e.target.id === "ti-kind")
      for (const card of all("#ti-evidence article"))
        card.hidden = !!e.target.value && card.dataset.kind !== e.target.value;
    if (e.target.id === "decisionSide")
      for (const a of all(".decision-list article[data-side]"))
        a.hidden = !!e.target.value && a.dataset.side !== e.target.value;
    if (["ti-search","ti-result","ti-completeness"].includes(e.target.id) || e.target.dataset.historyFilter) {
      const filters = all("[data-history-filter]").filter(el=>el.value);
      const query = q("#ti-search").value.trim().toLowerCase();
      const status = q("#ti-completeness").value;
      const visible = [];
      for (const tr of all("[data-verdict]")) {
        const r = historyRows[tr.dataset.report];
        tr.hidden = ![r.map_name,r.player_name].some(x=>String(x||"").toLowerCase().includes(query)) ||
          (status && status !== (r.incomplete ? "partial" : r.version === REPORT_VERSION ? "complete" : "old")) ||
          !tr.dataset.verdict.includes(q("#ti-result").value) ||
          filters.some(el=>r[el.dataset.historyFilter]!==el.value);
        if (!tr.hidden) visible.push(r);
      }
      q("#ti-history-summary").innerHTML=historySummary(visible);
    }
    if (["ti-query","ti-library-kind","ti-library-map"].includes(e.target.id)) filterCatalog();
    if (e.target.dataset.plan) {
      try {
        const scope=weekScope(),key=e.target.dataset.plan;
        if(!scope||!q("#trainingFocus").contains(e.target)||!key.startsWith(scope.key+"-"))return;
        const values = scope.memory?(scope.memory.get(key)||[]):JSON.parse(localStorage.getItem(key) || "[]");
        if (!Array.isArray(values)) throw new Error("Invalid weekly plan");
        const done = new Set(values);
        if (e.target.checked) done.add(e.target.value);
        else done.delete(e.target.value);
        if(scope.memory)scope.memory.set(key,[...done]);
        else localStorage.setItem(key, JSON.stringify([...done]));
        q("#trainingFocus").innerHTML=weeklyPlan();
      } catch {
        e.target.checked = !e.target.checked;
        alert("Не удалось сохранить отметку");
      }
    }
  });
  window.tactical = { grenadeLabel, recordedShot, episodeOutcome:r=>knownResult(r)?(r.won?"Победа":"Поражение"):"Итог неизвестен", sessionTasks, roundTimeLabel, coachEvent, coachCard, coachReview, coachMoments, coachPicks, coachLesson, weeklyPlan, awpMovement, loadout, radarInventory, roundRoles, weaponRoles, route, refresh, history, library, versus, preview, catalog };
  if (captainAllowed && location.pathname === "/knowledge") page("knowledge");
  else route("review");
})();
