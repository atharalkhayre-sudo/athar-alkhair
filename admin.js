(() => {
  const cfg = window.CAMPAIGN_CONFIG || {};
  const configured = cfg.SUPABASE_URL && cfg.SUPABASE_ANON_KEY && window.supabase;
  const db = configured ? window.supabase.createClient(cfg.SUPABASE_URL, cfg.SUPABASE_ANON_KEY) : null;
  const $ = id => document.getElementById(id);
  const money = n => Number(n || 0).toLocaleString("en-US") + " جنيه";
  const safe = v => String(v ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
  const statusLabel = { pending:"بانتظار التحقق", verified:"موثّقة", rejected:"مرفوضة" };
  let cases = [], donations = [], donationStatus = "pending", proofUrl = "";

  const MAX_VIDEO_BYTES = Number(cfg.MAX_CASE_VIDEO_BYTES || (250 * 1024 * 1024));
  let currentImageUrl = "", currentVideoUrl = "";

  function inspectVideoDuration(file){
    return new Promise((resolve) => {
      try {
        const url = URL.createObjectURL(file);
        const vid = document.createElement("video");
        vid.preload = "metadata";
        const cleanupAndResolve = (val) => {
          URL.revokeObjectURL(url);
          resolve(val);
        };
        vid.onloadedmetadata = () => cleanupAndResolve(Number(vid.duration || 0) || null);
        vid.onerror = () => cleanupAndResolve(null);
        vid.src = url;
        setTimeout(() => cleanupAndResolve(null), 2500);
      } catch (_) {
        resolve(null);
      }
    });
  }

  function formatDurationLabel(sec){
    if (!sec || !isFinite(sec) || sec <= 0) return "أي مدة";
    const total = Math.round(sec);
    const hrs = Math.floor(total / 3600);
    const mins = Math.floor((total % 3600) / 60);
    const secs = total % 60;
    if (hrs > 0) return `${hrs}س ${mins}د ${secs}ث`;
    if (mins > 0) return `${mins}د ${secs}ث`;
    return `${secs}ث`;
  }

  function renderCaseMediaPreviews(imgUrl, vidUrl){
    const imgBox = $("caseImagePreview");
    const vidBox = $("caseVideoPreview");
    if (imgBox) {
      imgBox.innerHTML = imgUrl
        ? `<div>معاينة الصورة</div><img src="${safe(imgUrl)}" alt="صورة الحالة">`
        : "لا توجد صورة مرفقة للحالة";
    }
    if (vidBox) {
      vidBox.innerHTML = vidUrl
        ? `<div>معاينة الفيديو (يدعم أي مدة دون قيود)</div><video src="${safe(vidUrl)}" controls playsinline preload="metadata"></video>`
        : "لا يوجد فيديو مرفق للحالة (يدعم أي مدة دون قيود)";
    }
  }

  async function uploadCaseMedia(file, kind){
    if (!file) return null;
    if (kind === "image") {
      if (!["image/jpeg","image/png","image/webp"].includes(file.type)) throw new Error("صيغة صورة الحالة يجب أن تكون JPG أو PNG أو WEBP");
      if (file.size > 5 * 1024 * 1024) throw new Error("حجم صورة الحالة يجب ألا يتجاوز 5 ميجابايت");
    } else {
      if (!["video/mp4","video/webm","video/quicktime"].includes(file.type)) throw new Error("صيغة الفيديو يجب أن تكون MP4 أو WEBM أو MOV");
      if (MAX_VIDEO_BYTES > 0 && file.size > MAX_VIDEO_BYTES) throw new Error(`حجم الفيديو يجب ألا يتجاوز ${Math.round(MAX_VIDEO_BYTES / (1024 * 1024))} ميجابايت`);
    }
    const ext = (file.name.split(".").pop() || (kind === "image" ? "jpg" : "mp4")).toLowerCase().replace(/[^a-z0-9]/g, "");
    const path = `cases/${kind}-${Date.now()}-${crypto.randomUUID()}.${ext}`;
    const { error } = await db.storage.from("campaign-media").upload(path, file, { contentType:file.type });
    if (error) throw error;
    return db.storage.from("campaign-media").getPublicUrl(path).data.publicUrl;
  }

  function message(id, text, ok = false){ const el = $(id); el.textContent = text; el.style.color = ok ? "#216c45" : "#a94338"; }
  function toast(t){ const el = $("adminToast"); el.textContent = t; el.classList.add("show"); setTimeout(() => el.classList.remove("show"), 2400); }
  function fmtDate(d){ return d ? new Date(d).toLocaleString("ar-EG") : "—"; }

  async function refresh(){
    if (!db) return;
    const [c, d] = await Promise.all([
      db.from("campaign_cases").select("*").order("created_at", { ascending:false }),
      db.from("donations").select("*").order("created_at", { ascending:false })
    ]);
    if (c.error) { message("formMessage", "تعذر قراءة الحالات: " + c.error.message); return; }
    if (d.error) { message("settingsMessage", "تعذر قراءة التبرّعات: " + d.error.message); return; }
    cases = c.data || []; donations = d.data || [];
    $("statCases").textContent = cases.length;
    $("statActive").textContent = cases.filter(x => x.active).length;
    $("statRaised").textContent = money(cases.reduce((a,x) => a + Number(x.raised || 0), 0));
    $("statPending").textContent = donations.filter(x => x.status === "pending").length;
    renderCases(); renderDonations();
  }

  function renderCases(){
    const q = $("adminSearch").value.trim().toLowerCase();
    const list = cases.filter(c => c.title.toLowerCase().includes(q));
    $("adminCases").innerHTML = list.length ? list.map(c => `
      <div class="admin-card">
        <div><b>${safe(c.title)}</b><small>${safe(c.category)} · ${money(c.raised)} / ${money(c.goal)} · ${c.active ? "منشورة" : "مخفية"}</small></div>
        <div class="admin-card-actions"><button class="mini-btn" data-edit="${c.id}">تعديل</button><button class="mini-btn no" data-delete="${c.id}">حذف</button></div>
      </div>`).join("") : '<div class="empty-list">لا توجد حالات بعد.</div>';
  }

  function renderDonations(){
    const list = donationStatus === "all" ? donations : donations.filter(d => d.status === donationStatus);
    $("donationList").innerHTML = list.length ? list.map(d => {
      const c = cases.find(x => String(x.id) === String(d.case_id));
      const actions = d.status === "pending"
        ? `<button class="mini-btn ok" data-verify="${d.id}">تحقق واعتماد</button><button class="mini-btn no" data-reject="${d.id}">رفض</button>`
        : `<span class="status-pill status-${d.status}">${statusLabel[d.status]}</span>`;
      return `<div class="admin-card">
        <div><b>${money(d.amount)} — ${safe(d.method)}</b>
          <small>${safe(c ? c.title : "حالة محذوفة")} · ${fmtDate(d.created_at)}</small>
          <small>المرجع: ${safe(d.reference || "—")} · الرسالة: ${safe(d.note || "—")}</small>
        </div><div class="admin-card-actions">${actions}</div></div>`;
    }).join("") : '<div class="empty-list">لا توجد تبرّعات في هذا التصنيف.</div>';
  }

  function resetForm(){
    $("caseForm").reset(); $("caseId").value = ""; $("raised").value = 0;
    currentImageUrl = ""; currentVideoUrl = "";
    if ($("imageUrl")) $("imageUrl").value = "";
    if ($("videoUrl")) $("videoUrl").value = "";
    if ($("caseImageFile")) $("caseImageFile").value = "";
    if ($("caseVideoFile")) $("caseVideoFile").value = "";
    renderCaseMediaPreviews("", "");
    $("formTitle").textContent = "إضافة حالة جديدة"; $("saveBtn").textContent = "حفظ الحالة"; $("formMessage").textContent = "";
  }

  function editCase(id){
    const c = cases.find(x => String(x.id) === String(id)); if (!c) return;
    $("caseId").value = c.id; $("title").value = c.title; $("category").value = c.category;
    $("goal").value = c.goal; $("raised").value = c.raised; $("icon").value = c.icon || "♡";
    $("style").value = c.style || "family"; $("active").value = String(!!c.active);
    $("description").value = c.description || ""; $("need").value = c.need || "";
    currentImageUrl = c.image_url || ""; currentVideoUrl = c.video_url || "";
    if ($("imageUrl")) $("imageUrl").value = currentImageUrl;
    if ($("videoUrl")) $("videoUrl").value = currentVideoUrl;
    if ($("caseImageFile")) $("caseImageFile").value = "";
    if ($("caseVideoFile")) $("caseVideoFile").value = "";
    renderCaseMediaPreviews(currentImageUrl, currentVideoUrl);
    $("formTitle").textContent = "تعديل الحالة"; $("saveBtn").textContent = "حفظ التعديلات";
    window.scrollTo({ top:0, behavior:"smooth" });
  }

  async function loadSettings(){
    const { data, error } = await db.from("campaign_settings").select("*").eq("id", 1).maybeSingle();
    if (error) { message("settingsMessage", "تعذر قراءة الإعدادات: " + error.message); return; }
    if (!data) return;
    $("ownerNameInput").value = data.owner_name || "";
    $("licenseInput").value = data.license_no || "";
    $("proofNoteInput").value = data.proof_note || "";
    proofUrl = data.proof_url || "";
    $("proofPreview").innerHTML = proofUrl ? `<img src="${safe(proofUrl)}" alt="الإثبات">` : "لا توجد صورة مرفقة";
  }

  async function uploadProof(file){
    if (!file) return proofUrl;
    if (!["image/jpeg","image/png","image/webp"].includes(file.type)) throw new Error("صيغة الصورة يجب أن تكون JPG أو PNG أو WEBP");
    if (file.size > 5 * 1024 * 1024) throw new Error("حجم الصورة يجب ألا يتجاوز 5 ميجابايت");
    const ext = file.name.split(".").pop().toLowerCase();
    const path = `proof-${Date.now()}-${crypto.randomUUID()}.${ext}`;
    const { error } = await db.storage.from("campaign-proofs").upload(path, file, { contentType:file.type });
    if (error) throw error;
    return db.storage.from("campaign-proofs").getPublicUrl(path).data.publicUrl;
  }

  $("loginForm").addEventListener("submit", async e => {
    e.preventDefault();
    if (!db) return message("loginMessage", "أضف إعدادات Supabase في config.js أولًا");
    const { error } = await db.auth.signInWithPassword({ email:$("email").value, password:$("password").value });
    if (error) return message("loginMessage", "تعذر تسجيل الدخول. راجع البريد وكلمة المرور.");
    await showDashboard();
  });

  let dashboardCheck = false;
  async function showDashboard(){
    if (dashboardCheck || !db) return;
    dashboardCheck = true;
    $("loginPanel").hidden = false; $("dashboard").hidden = true;
    const { data:{ session }, error:sessionError } = await db.auth.getSession();
    if (sessionError) { dashboardCheck = false; return message("loginMessage", "تعذر التحقق من جلسة الدخول."); }
    if (!session) { dashboardCheck = false; return; }
    const allow = await db.from("admin_users").select("email").eq("email", session.user.email.toLowerCase()).maybeSingle();
    if (allow.error && ["PGRST205", "42P01"].includes(allow.error.code)) {
      await db.auth.signOut();
      $("loginPanel").hidden = false; $("dashboard").hidden = true;
      dashboardCheck = false;
      return message("loginMessage", "نفّذ supabase-schema.sql أولًا لإنشاء جداول الحملة.");
    }
    if (!allow.data) {
      await db.auth.signOut();
      $("loginPanel").hidden = false; $("dashboard").hidden = true;
      dashboardCheck = false;
      return message("loginMessage", "هذا الحساب غير مخول بإدارة الحملة. أضف بريده إلى admin_users.");
    }
    $("loginPanel").hidden = true; $("dashboard").hidden = false;
    await Promise.all([refresh(), loadSettings()]);
    dashboardCheck = false;
  }

  $("logoutBtn").onclick = async () => { await db.auth.signOut(); $("dashboard").hidden = true; $("loginPanel").hidden = false; resetForm(); };

  $("caseForm").addEventListener("submit", async e => {
    e.preventDefault();
    const btn = $("saveBtn"); btn.disabled = true; btn.textContent = "جارٍ الحفظ...";
    try {
      const id = $("caseId").value;
      const imgFile = $("caseImageFile") ? $("caseImageFile").files[0] : null;
      const vidFile = $("caseVideoFile") ? $("caseVideoFile").files[0] : null;
      let finalImageUrl = ($("imageUrl") ? $("imageUrl").value.trim() : "") || currentImageUrl;
      let finalVideoUrl = ($("videoUrl") ? $("videoUrl").value.trim() : "") || currentVideoUrl;
      if (imgFile) finalImageUrl = await uploadCaseMedia(imgFile, "image");
      if (vidFile) finalVideoUrl = await uploadCaseMedia(vidFile, "video");
      const payload = {
        title:$("title").value.trim(), category:$("category").value,
        goal:Number($("goal").value),
        icon:$("icon").value, style:$("style").value,
        description:$("description").value.trim(), need:$("need").value.trim(),
        image_url:finalImageUrl, video_url:finalVideoUrl,
        active:$("active").value === "true"
      };
      if (!payload.title || !(payload.goal > 0)) throw new Error("أدخل عنوانًا وهدفًا صحيحًا");
      const res = id ? await db.from("campaign_cases").update(payload).eq("id", id)
                     : await db.from("campaign_cases").insert({ ...payload, raised:0 });
      if (res.error) throw res.error;
      message("formMessage", "تم حفظ الحالة بنجاح.", true); resetForm(); await refresh(); toast("تم حفظ الحالة");
    } catch (err) { message("formMessage", "حدث خطأ: " + err.message); }
    finally { btn.disabled = false; btn.textContent = $("caseId").value ? "حفظ التعديلات" : "حفظ الحالة"; }
  });

  $("resetBtn").onclick = resetForm;
  $("adminSearch").addEventListener("input", renderCases);

  $("adminCases").addEventListener("click", async e => {
    const edit = e.target.closest("[data-edit]"); if (edit) return editCase(edit.dataset.edit);
    const del = e.target.closest("[data-delete]");
    if (del) {
      const c = cases.find(x => String(x.id) === String(del.dataset.delete)); if (!c) return;
      if (!confirm(`هل تريد حذف الحالة «${c.title}»؟`)) return;
      const { error } = await db.from("campaign_cases").delete().eq("id", c.id);
      if (error) return toast("تعذر الحذف: " + error.message);
      await refresh(); toast("تم حذف الحالة");
    }
  });

  document.querySelectorAll(".tab").forEach(t => t.addEventListener("click", () => {
    document.querySelectorAll(".tab").forEach(x => x.classList.remove("active"));
    t.classList.add("active");
    document.querySelectorAll(".tab-panel").forEach(p => p.classList.add("hidden"));
    $(t.dataset.tab).classList.remove("hidden");
  }));

  document.querySelectorAll(".donation-filter .filter").forEach(b => b.addEventListener("click", () => {
    document.querySelectorAll(".donation-filter .filter").forEach(x => x.classList.remove("active"));
    b.classList.add("active"); donationStatus = b.dataset.status; renderDonations();
  }));

  $("donationList").addEventListener("click", async e => {
    const ok = e.target.closest("[data-verify]"), no = e.target.closest("[data-reject]");
    const id = ok ? ok.dataset.verify : no ? no.dataset.reject : null; if (!id) return;
    if (no && !confirm("هل تريد رفض هذا التبرّع؟")) return;
    const { error } = await db.rpc(ok ? "verify_donation" : "reject_donation", { p_id:Number(id) });
    if (error) return toast("تعذر تحديث التبرّع: " + error.message);
    await refresh(); toast(ok ? "تم اعتماد التبرّع وإضافته إلى الحالة" : "تم رفض التبرّع");
  });

  if ($("caseImageFile")) {
    $("caseImageFile").addEventListener("change", e => {
      const f = e.target.files[0]; if (!f) return;
      $("caseImagePreview").innerHTML = `<div>معاينة الصورة المختارة</div><img src="${URL.createObjectURL(f)}" alt="معاينة الصورة">`;
    });
  }
  if ($("imageUrl")) {
    $("imageUrl").addEventListener("input", () => {
      renderCaseMediaPreviews($("imageUrl").value.trim(), $("videoUrl") ? $("videoUrl").value.trim() : "");
    });
  }
  if ($("caseVideoFile")) {
    $("caseVideoFile").addEventListener("change", async e => {
      const f = e.target.files[0]; if (!f) return;
      if (MAX_VIDEO_BYTES > 0 && f.size > MAX_VIDEO_BYTES) {
        const msg = `حجم الفيديو يتجاوز الحد المسموح (${Math.round(MAX_VIDEO_BYTES / (1024 * 1024))} ميجابايت)`;
        e.target.value = "";
        $("caseVideoPreview").innerHTML = `<span style="color:#a94338">${safe(msg)}</span>`;
        toast(msg);
        return;
      }
      const dur = await inspectVideoDuration(f);
      $("caseVideoPreview").innerHTML = `<div>فيديو جاهز بأي مدة (المدة: ${safe(formatDurationLabel(dur))})</div><video src="${URL.createObjectURL(f)}" controls playsinline preload="metadata"></video>`;
    });
  }
  if ($("videoUrl")) {
    $("videoUrl").addEventListener("input", () => {
      renderCaseMediaPreviews($("imageUrl") ? $("imageUrl").value.trim() : "", $("videoUrl").value.trim());
    });
  }

  $("proofFile").addEventListener("change", e => {
    const f = e.target.files[0]; if (!f) return;
    $("proofPreview").innerHTML = `<img src="${URL.createObjectURL(f)}" alt="معاينة الإثبات">`;
  });

  $("settingsForm").addEventListener("submit", async e => {
    e.preventDefault();
    const btn = $("saveSettingsBtn"); btn.disabled = true; btn.textContent = "جارٍ الحفظ...";
    try {
      const url = await uploadProof($("proofFile").files[0]);
      const { error } = await db.from("campaign_settings").update({
        owner_name:$("ownerNameInput").value.trim() || "أثر الخير",
        license_no:$("licenseInput").value.trim(),
        proof_note:$("proofNoteInput").value.trim(),
        proof_url:url, updated_at:new Date().toISOString(),
      }).eq("id", 1);
      if (error) throw error;
      proofUrl = url; message("settingsMessage", "تم حفظ بيانات الحملة.", true); toast("تم حفظ البيانات");
    } catch (err) { message("settingsMessage", "حدث خطأ: " + err.message); }
    finally { btn.disabled = false; btn.textContent = "حفظ بيانات الحملة"; }
  });

  if (!configured) {
    message("loginMessage", "أضف رابط Supabase والمفتاح العام في config.js ثم أعد التحميل");
  } else {
    db.auth.onAuthStateChange((event) => { if (event === "SIGNED_IN" || event === "SIGNED_OUT" || event === "TOKEN_REFRESHED") showDashboard(); });
    showDashboard();
  }
})();
