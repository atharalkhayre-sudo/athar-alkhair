const cfg = window.CAMPAIGN_CONFIG || {};
const db = (window.supabase && cfg.SUPABASE_URL && cfg.SUPABASE_ANON_KEY)
  ? window.supabase.createClient(cfg.SUPABASE_URL, cfg.SUPABASE_ANON_KEY)
  : null;
const PHONE = cfg.PHONE || "+201026679987";
const METHODS = Array.isArray(cfg.METHODS) ? cfg.METHODS : ["InstaPay", "فودافون كاش"];
const UNLIMITED_VIDEO_DURATION = true;
const $ = id => document.getElementById(id);

let cases = [], activeCase = null, amount = 0, method = "", currentCat = "الكل", setupMode = false;

function esc(s){ return String(s ?? "").replace(/[&<>"']/g, m => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[m])); }
function money(n){ return Number(n || 0).toLocaleString("en-US") + " جنيه"; }
function toast(t){
  const el = $("toast"); el.textContent = t; el.classList.add("show");
  clearTimeout(el._timer); el._timer = setTimeout(() => el.classList.remove("show"), 2600);
}

function openLogin(){
  $("loginModal").classList.remove("hidden");
  $("loginError").textContent = "";
  setTimeout(() => $("loginEmail").focus(), 60);
}
function closeLogin(){
  $("loginModal").classList.add("hidden");
  $("loginError").textContent = "";
}
$("publicLoginForm").addEventListener("submit", async e => {
  e.preventDefault();
  if (!db) { $("loginError").textContent = "أضف إعدادات Supabase في config.js أولًا"; return; }
  const btn = $("loginSubmit"); btn.disabled = true; btn.textContent = "جارٍ الدخول...";
  try {
    const { data, error } = await db.auth.signInWithPassword({
      email:$("loginEmail").value, password:$("loginPassword").value
    });
    if (error) throw error;
    const allow = await db.from("admin_users").select("email").eq("email", data.user.email).maybeSingle();
    if (allow.error && ["PGRST205", "42P01"].includes(allow.error.code)) throw new Error("نفّذ supabase-schema.sql أولًا");
    if (!allow.data) { await db.auth.signOut(); throw new Error("هذا الحساب غير مخول بإدارة الحملة"); }
    window.location.href = "admin.html";
  } catch (err) {
    $("loginError").textContent = err.message === "Invalid login credentials"
      ? "البريد الإلكتروني أو كلمة المرور غير صحيحة" : err.message;
  } finally { btn.disabled = false; btn.textContent = "تسجيل الدخول"; }
});
document.addEventListener("keydown", e => { if (e.key === "Escape") closeLogin(); });

function go(id){
  document.querySelectorAll(".page").forEach(p => p.classList.remove("active"));
  const el = $(id); if (el) el.classList.add("active");
  $("mainLinks").classList.remove("open");
  window.scrollTo({ top:0, behavior:"smooth" });
  if (id === "home") renderCases(currentCat);
}

function renderCardMedia(c){
  const hasImg = !!(c.image_url && String(c.image_url).trim());
  const hasVid = !!(c.video_url && String(c.video_url).trim());
  const badge = hasVid ? '<span class="media-badge">▶ فيديو (أي مدة)</span>' : (hasImg ? '<span class="media-badge">🖼 صورة</span>' : '');
  if (hasImg) {
    return `${badge}<img src="${esc(c.image_url)}" alt="${esc(c.title)}" loading="lazy">`;
  }
  if (hasVid) {
    return `${badge}<video src="${esc(c.video_url)}#t=0.5" muted playsinline preload="metadata"></video>`;
  }
  return `<span>${esc(c.icon || "♡")}</span>`;
}

function renderCases(cat = "الكل"){
  currentCat = cat;
  const list = cases.filter(c => cat === "الكل" || (c.category || c.cat) === cat);
  $("caseCards").innerHTML = list.map(c => `
    <article class="case-card">
      <div class="case-image ${esc(c.style || "family")}">${renderCardMedia(c)}</div>
      <div class="case-body">
        <span class="tag">${esc(c.category || c.cat)}</span>
        <h3>${esc(c.title)}</h3>
        <p>${esc(c.description || c.desc || "")}</p>
        <div class="card-actions">
          <button class="btn outline" onclick="showDetail(${c.id})">تفاصيل الحالة</button>
          <button class="btn primary" onclick="showDetail(${c.id});setTimeout(startDonation,60)">تبرّع</button>
        </div>
      </div>
    </article>`).join("") || '<div class="empty">لا توجد حالات في هذا التصنيف حاليًا.</div>';
  $("caseCount").textContent = cases.length;
}

$("filters").addEventListener("click", e => {
  const b = e.target.closest("button[data-cat]"); if (!b) return;
  document.querySelectorAll(".filter").forEach(x => x.classList.remove("active"));
  b.classList.add("active");
  renderCases(b.dataset.cat);
});

$("menuBtn").addEventListener("click", () => $("mainLinks").classList.toggle("open"));

function showDetail(id){
  activeCase = cases.find(c => String(c.id) === String(id)); if (!activeCase) return;
  $("detailTitle").textContent = activeCase.title;
  $("detailHeading").textContent = activeCase.title;
  $("detailCategory").textContent = (activeCase.category || activeCase.cat);
  $("detailStory").textContent = activeCase.description || activeCase.desc || "";
  $("detailNeed").textContent = activeCase.need || "";
  const visual = $("detailVisual");
  visual.className = "detail-visual case-image " + (activeCase.style || "family");
  const hasImg = !!(activeCase.image_url && String(activeCase.image_url).trim());
  if (hasImg) {
    visual.innerHTML = `<img src="${esc(activeCase.image_url)}" alt="${esc(activeCase.title)}">`;
  } else {
    visual.textContent = activeCase.icon || "♡";
  }
  const vidBox = $("detailVideoBox");
  const vidEl = $("detailVideo");
  const hasVid = !!(activeCase.video_url && String(activeCase.video_url).trim());
  if (vidBox && vidEl) {
    if (hasVid) {
      vidBox.classList.remove("hidden");
      vidEl.src = activeCase.video_url;
      $("detailVideoNote").textContent = "مقطع فيديو مرفق للحالة (يدعم أي مدة دون قيود)";
      vidEl.onloadedmetadata = () => {
        if (vidEl.duration && isFinite(vidEl.duration)) {
          const total = Math.round(vidEl.duration);
          const hrs = Math.floor(total / 3600);
          const mins = Math.floor((total % 3600) / 60);
          const secs = total % 60;
          const durStr = hrs > 0 ? `${hrs}س ${mins}د ${secs}ث` : (mins > 0 ? `${mins}د ${secs}ث` : `${secs}ث`);
          $("detailVideoNote").textContent = `مقطع فيديو مرفق للحالة (المدة الكاملة: ${durStr} — يدعم أي مدة)`;
        }
      };
    } else {
      vidBox.classList.add("hidden");
      vidEl.removeAttribute("src");
      vidEl.load();
    }
  }
  go("detail");
}

function startDonation(){
  if (!activeCase) return;
  amount = 0; method = "";
  $("donateCaseName").textContent = "الحالة المختارة: " + activeCase.title;
  $("customAmount").value = "";
  $("transferRef").value = ""; $("donorNote").value = "";
  document.querySelectorAll(".amount,.method").forEach(x => x.classList.remove("selected"));
  nextStep(1); go("donate");
}

document.querySelectorAll(".amount").forEach(b => b.addEventListener("click", () => {
  document.querySelectorAll(".amount").forEach(x => x.classList.remove("selected"));
  b.classList.add("selected"); amount = Number(b.dataset.amount); $("customAmount").value = "";
}));
$("customAmount").addEventListener("input", e => {
  amount = Number(e.target.value);
  document.querySelectorAll(".amount").forEach(x => x.classList.remove("selected"));
});
document.querySelectorAll(".method").forEach(b => b.addEventListener("click", () => {
  document.querySelectorAll(".method").forEach(x => x.classList.remove("selected"));
  b.classList.add("selected"); method = b.dataset.method;
}));

function copyNumber(){
  if (navigator.clipboard && navigator.clipboard.writeText) {
    navigator.clipboard.writeText(PHONE)
      .then(() => toast("تم نسخ رقم التحويل")).catch(() => toast("الرقم: " + PHONE));
  } else toast("الرقم: " + PHONE);
}

async function nextStep(n){
  if (n === 2 && (!amount || amount < 1 || amount > 1000000)) { toast("من فضلك اختر مبلغًا صحيحًا"); return; }
  if (n === 3 && !method) { toast("اختر وسيلة التحويل أولًا"); return; }
  if (n === 3) {
    $("chosenAmount").textContent = money(amount);
    $("chosenMethod").textContent = method;
  }
  if (n === 4) {
    $("receiptCase").textContent = activeCase.title;
    $("receiptAmount").textContent = money(amount);
    $("receiptMethod").textContent = method;
    if (!db || setupMode) { toast("التبرع غير متاح قبل إعداد قاعدة بيانات الحملة"); return; }
    if (db && !setupMode) {
      const { error } = await db.from("donations").insert({
        case_id: activeCase.id, amount, method,
        reference: $("transferRef").value.trim(),
        note: $("donorNote").value.trim(),
        status: "pending"
      });
      if (error) { toast("تعذر تسجيل نية التبرّع: " + error.message); return; }
    }
  }
  for (let i = 1; i <= 4; i++) {
    $("donateStep" + i).classList.toggle("hidden", i !== n);
    $("s" + i).classList.toggle("done", i <= n);
  }
}

function applySettings(s){
  $("ownerName").textContent = s.owner_name || "أثر الخير";
  $("licenseNo").textContent = s.license_no || "";
  $("licenseRow").classList.toggle("hidden", !s.license_no);
  const proof = $("proofBox");
  const hasProof = !!(s.proof_url || s.proof_note);
  proof.classList.toggle("hidden", !hasProof);
  $("proofNote").textContent = s.proof_note || "";
  if (s.proof_url) { $("proofImage").src = s.proof_url; $("proofImage").style.display = "block"; }
  else $("proofImage").style.display = "none";
}

async function loadData(){
  if (!db) {
    setupMode = true; cases = [];
    $("setupNotice").classList.remove("hidden"); renderCases(); return;
  }
  const [{ data, error }, settings] = await Promise.all([
    db.from("campaign_cases").select("*").eq("active", true).order("created_at", { ascending:false }),
    db.from("campaign_settings").select("*").eq("id", 1).maybeSingle()
  ]);
  const missingTable = error && ["PGRST205", "42P01"].includes(error.code);
  if (missingTable) {
    setupMode = true; cases = [];
    $("setupNotice").classList.remove("hidden");
  } else {
    cases = error ? [] : (data || []).map(c => ({...c, cat:c.category || c.cat}));
    if (error) toast("تعذر تحميل الحالات من قاعدة البيانات");
  }
  if (settings.data) applySettings(settings.data);
  renderCases(currentCat);
}

loadData();

document.querySelectorAll(".phone-number").forEach(el => { el.textContent = PHONE; });
const methodLabels = METHODS.join(" — ");
document.querySelectorAll(".method-labels").forEach(el => { el.textContent = methodLabels; });
