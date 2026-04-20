const api = async (path, method = "GET", body) => {
  const token = localStorage.getItem("token") || "";
  const res = await fetch(path, {
    method,
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${token}`,
    },
    body: body ? JSON.stringify(body) : undefined,
  });
  return res.json();
};

let selectedClassId = null;
const byId = (id) => document.getElementById(id);

async function refreshMeta() {
  const meta = await api("/api/meta");
  byId("ai-status").textContent = meta.ai_enabled
    ? `${meta.ai_provider} (${meta.model}) enabled`
    : "disabled (set GROQ_API_KEY)";
}

async function refreshClasses() {
  const classes = await api("/api/classes");
  const el = byId("classes");
  el.innerHTML = "";
  classes.forEach((c) => {
    const li = document.createElement("li");
    li.innerHTML = `<button class='ghost'>Open</button><div><strong>${c.title}</strong><br/><span>${c.description}</span></div>`;
    li.querySelector("button").onclick = () => {
      selectedClassId = c.id;
      byId("selected-class").textContent = `${c.title} (#${c.id})`;
    };
    el.appendChild(li);
  });
}

byId("register").onclick = async () => {
  const r = await api("/api/auth/register", "POST", {
    name: byId("name").value,
    email: byId("email").value,
    password: byId("password").value,
  });
  byId("auth-msg").textContent = r.error || `${r.message} Verify here (demo): ${r.debug_verify_link}`;
};

byId("login").onclick = async () => {
  const r = await api("/api/auth/login", "POST", {
    email: byId("email").value,
    password: byId("password").value,
  });
  if (r.token) {
    localStorage.setItem("token", r.token);
    byId("auth-msg").textContent = `Welcome ${r.user.name}`;
    refreshClasses();
  } else {
    byId("auth-msg").textContent = r.error || "Login failed";
  }
};

byId("add-class").onclick = async () => {
  await api("/api/classes", "POST", {
    title: byId("class-title").value,
    description: byId("class-desc").value,
  });
  byId("class-title").value = "";
  byId("class-desc").value = "";
  refreshClasses();
};

byId("add-material").onclick = async () => {
  if (!selectedClassId) return alert("Select a class first");
  const r = await api(`/api/classes/${selectedClassId}/materials`, "POST", {
    title: byId("mat-title").value,
    content: byId("mat-content").value,
    resource_url: byId("mat-url").value,
  });
  alert(`Saved. AI summary:\n\n${r.ai_summary || "(none)"}`);
};

byId("add-mastery").onclick = async () => {
  if (!selectedClassId) return alert("Select a class first");
  const r = await api(`/api/classes/${selectedClassId}/mastery`, "POST", {
    topic: byId("topic").value,
    status: byId("status").value,
    notes: byId("mastery-notes").value,
  });
  alert(`Saved. AI coach tip:\n\n${r.ai_coach_tip || "(none)"}`);
};

byId("book-tutor").onclick = async () => {
  if (!selectedClassId) return alert("Select a class first");
  const r = await api(`/api/classes/${selectedClassId}/tutoring`, "POST", {
    topic: byId("tutor-topic").value,
    session_time: new Date(byId("tutor-time").value).toISOString(),
    duration_minutes: 45,
    mode: "video",
    notes: "Booked from dashboard",
  });
  alert(`Booked. AI lesson plan:\n\n${r.ai_lesson_plan || "(none)"}`);
};

document.querySelectorAll(".start-assess").forEach((btn) => {
  btn.onclick = async () => {
    if (!selectedClassId) return alert("Select a class first");
    const data = await api(`/api/classes/${selectedClassId}/assessments/start`, "POST", { kind: btn.dataset.kind });
    const holder = byId("assessment");
    holder.innerHTML = `<h3>${data.kind.toUpperCase()} started</h3>`;

    data.questions.forEach((q) => {
      const block = document.createElement("div");
      block.innerHTML = `<p>${q.prompt}</p><input id='q-${q.id}' placeholder='Your answer'/>`;
      holder.appendChild(block);
    });

    const submit = document.createElement("button");
    submit.textContent = "Submit assessment";
    submit.onclick = async () => {
      const answers = {};
      data.questions.forEach((q) => (answers[q.id] = byId(`q-${q.id}`).value));
      const result = await api(`/api/assessments/${data.attempt_id}/submit`, "POST", { answers });
      alert(`Score: ${result.score}%\n\nAI feedback:\n${result.ai_feedback || "(none)"}`);
    };
    holder.appendChild(submit);
  };
});

byId("load-history").onclick = async () => {
  if (!selectedClassId) return alert("Select a class first");
  const history = await api(`/api/classes/${selectedClassId}/assessments`);
  byId("history").textContent = JSON.stringify(history, null, 2);
};

refreshMeta();
