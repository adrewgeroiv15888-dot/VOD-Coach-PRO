// Executes the REAL page (HTML+JS) in jsdom against a live VOD Coach server. Not a visual/browser test:
// it verifies behaviour (DOM state, buttons, job bar, tabs), not pixels. Usage: node job_flow.js <baseUrl> <slow|ok> <demoPath>
const { JSDOM, VirtualConsole } = require("jsdom");
const [base, scenario, demo] = process.argv.slice(2);
const checks = [];
const jsdomErrors = [];
const check = (name, ok, extra = "") => { checks.push({ name, ok: !!ok, extra }); };
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
async function waitFor(fn, ms = 20000, what = "condition") {
  const t = Date.now();
  while (Date.now() - t < ms) { try { if (fn()) return true; } catch (e) {} await sleep(100); }
  throw new Error("timeout waiting for " + what);
}
(async () => {
  const alerts = [];
  const virtualConsole = new VirtualConsole();
  virtualConsole.on("jsdomError", e => jsdomErrors.push(e.stack || e.message));
  const dom = await JSDOM.fromURL(base, {
    runScripts: "dangerously", resources: "usable", pretendToBeVisual: true, virtualConsole,
    beforeParse(window) {
      window.fetch = (u, o) => fetch(new URL(u, base), o);
      window.alert = (m) => alerts.push(String(m));
    },
  });
  const w = dom.window, d = w.document;
  const bar = () => d.querySelector("#jobbar").textContent;
  const btn = (root, text) => [...root.querySelectorAll("button")].find((b) => b.textContent.trim() === text);
  await waitFor(() => d.querySelector("#path"), 15000, "page render");
  check("page renders with input and compact main navigation", d.querySelectorAll("#nav button").length >= 3);
  d.querySelector("#path").value = demo;
  if (scenario === "slow") {
    w.doScan();
    await waitFor(() => bar().includes("Загрузка демки") && btn(d.querySelector("#jobbar"), "Отменить"), 20000, "running job bar");
    check("job bar shows stage text and elapsed time", /Этап \d из 4/.test(bar()) && /прошло [\d.]+ с/.test(bar()));
    await waitFor(() => { const b = d.querySelector("button[onclick='doScan()']"); return b && b.disabled; }, 10000, "start disabled");
    check("start button is disabled while a job runs", true);
    btn(d.querySelector("#jobbar"), "Отменить").click();
    await waitFor(() => bar().includes("Отменено"), 20000, "cancelled state");
    check("cancel works and UI shows cancelled", true);
    check("retry button offered after cancel", !!btn(d.querySelector("#jobbar"), "Повторить"));
    btn(d.querySelector("#jobbar"), "Повторить").click();
    await waitFor(() => btn(d.querySelector("#jobbar"), "Отменить"), 20000, "retry running");
    check("retry starts a new job", true);
    btn(d.querySelector("#jobbar"), "Отменить").click();
    await waitFor(() => bar().includes("Отменено"), 20000, "second cancel");
    check("second cancel works", true);
  } else {
    w.doScan();
    await waitFor(() => bar().includes("Готово за"), 30000, "scan done");
    await waitFor(() => d.querySelector("#pl"), 10000, "player select");
    check("scan fills player list (10 players)", d.querySelectorAll("#pl option").length === 10);
    check("job bar reports total time and peak memory", /пик памяти [\d.]+ МБ/.test(bar()));
    d.querySelector("#pl").value = "1";
    w.doAnalyze();
    await waitFor(() => d.querySelectorAll(".match-tabs button").length === 4, 30000, "match workspace tabs");
    check("analysis opens a dedicated match workspace", d.querySelectorAll(".match-tabs button").length === 4 && !!d.querySelector(".player-overview"));
    const loadoutHtml = w.renderLoadoutVisual({ inventory: "ak47, kevlar, flashbang" });
    check("2D loadout separates armor from weapons and keeps grenade icons in a compact row",
      loadoutHtml.includes("loadout-weapons") && loadoutHtml.includes("loadout-nades") && !loadoutHtml.includes("Kevlar"));
    check("2D armor badge renders beside player vitals", w.renderArmorBadge({ armor: 75 }).includes("armor-vitals"));
    check("utility throw fallback counts the player's recorded grenade trajectories",
      w.teamMetric({ capabilities: { grenades: true }, players: { "1": { name: "P1" } }, grenade_trajectories: [{ player: "P1" }, { player: "P1" }] },
        { steamid: "1" }, "utility_throws") === 2);
    check("utility throws remain unknown when grenade telemetry is unavailable",
      w.teamMetric({ capabilities: { grenades: false }, players: { "1": { name: "P1" } }, grenade_trajectories: [] },
        { steamid: "1" }, "utility_throws") === "—");
    w.eval('state.mapRound = 1');
    const mergedArmor = w.mapPlayerInventory({ steamid: "1", inventory: "ak47" },
      { item_events: [{ steamid: "1", round: 1, tick: 20, item: "item_assaultsuit", action: "purchase" }] }, 30);
    check("2D inventory merges purchased armor omitted by periodic inventory snapshots",
      mergedArmor.some(item => /assaultsuit/i.test(item)));
    const buyHtml = w.roundBroadcast({ round: 1, player_side: "CT", freeze_end_tick: 30, won: true,
      kills: [], own_equipment: 0, enemy_equipment: 0 },
      { tick_rate: 64, map_snapshots: [{ round: 1, tick: 30, steamid: "1", name: "P1",
        side: "CT", health: 100, armor: 0, inventory: "ak47" }],
        item_events: [{ round: 1, tick: 20, steamid: "1", item: "item_assaultsuit", action: "purchase" }] });
    check("round buy HUD displays armor purchase next to HP even when snapshot armor is zero",
      buyHtml.includes("armor-vitals") && buyHtml.includes("куплена"));
    const tabText = d.querySelector(".match-tabs").textContent;
    check("match workspace has player, map, best moments and statistics tabs; standalone grenades tab is removed",
      /Игрок/.test(tabText) && /Карта/.test(tabText) && /Лучшие моменты/.test(tabText) &&
      /Статистика/.test(tabText) && !/Гранаты/.test(tabText) && !/Раунды/.test(tabText));
    [...d.querySelectorAll(".match-tabs button")].find(b => b.textContent.trim() === "Лучшие моменты").click();
    await waitFor(() => /Лучшие моменты|Мульти-киллы не найдены/.test(d.querySelector("#main").textContent), 10000, "best moments tab");
    check("best moments tab opens and explains its multi-kill criteria", !!d.querySelector(".moment-card") || d.querySelector("#main").textContent.includes("Мульти-киллы не найдены"));
    [...d.querySelectorAll(".match-tabs button")].find(b => b.textContent.trim() === "Статистика").click();
    await waitFor(() => !!d.querySelector(".match-outcome"), 10000, "match statistics");
    check("match statistics show result, contribution score and clickable round outcomes", !!d.querySelector(".match-outcome") && !!d.querySelector(".round-strip") && !!d.querySelector(".impact-card"));
    d.querySelector(".round-result").click();
    await waitFor(() => !!d.querySelector(".round-detail"), 10000, "expanded round details");
    check("clicking a round reveals team buys and round events", !!d.querySelector(".round-detail") && /СВОЯ КОМАНДА/.test(d.querySelector(".round-detail").textContent));
    w.go("history"); await waitFor(() => d.querySelector("#main").textContent.includes("P1"), 10000, "history");
    check("history lists the saved analysis", true);
    w.go("settings"); await waitFor(() => d.querySelector("#main").textContent.includes("Система"), 10000, "settings");
    check("settings tab shows system info", d.querySelector("#main").textContent.includes("Журнал"));
  }
  check("no unexpected alerts", alerts.length === 0, alerts.join(" | "));
  const failedChecks = checks.filter((c) => !c.ok);
  if (failedChecks.length) console.log("FAILED_CHECKS " + JSON.stringify(failedChecks));
  console.log(JSON.stringify({ scenario, checks, jsdomErrors }));
  process.exit(failedChecks.length === 0 ? 0 : 1);
})().catch((e) => { console.log(JSON.stringify({ scenario, checks, jsdomErrors, fatal: String(e) })); process.exit(2); });
