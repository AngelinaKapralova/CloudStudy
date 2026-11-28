const API = "/api";
const TOKEN_KEY = "lms_token";

let token = localStorage.getItem(TOKEN_KEY);
let notifyTimer = null;

const $ = (selector) => document.querySelector(selector);

function escapeHtml(value) {
  const map = {
    "&": "&amp;",
    "<": "&lt;",
    ">": "&gt;",
    '"': "&quot;",
    "'": "&#39;",
  };

  return String(value).replace(/[&<>"']/g, (char) => map[char]);
}

function notify(text) {
  const notice = $("#notice");
  if (!notice) return;

  notice.textContent = text;
  notice.classList.add("show");

  clearTimeout(notifyTimer);
  notifyTimer = setTimeout(() => {
    notice.classList.remove("show");
  }, 3000);
}

async function request(path, options = {}) {
  const headers = {
    "Content-Type": "application/json",
    ...(options.headers || {}),
  };

  if (token) {
    headers.Authorization = `Bearer ${token}`;
  }

  const response = await fetch(`${API}${path}`, {
    ...options,
    headers,
  });

  const data = await response.json().catch(() => ({ detail: "Ошибка сервера" }));

  if (!response.ok) {
    throw new Error(data.detail || "Ошибка запроса");
  }

  return data;
}

function formData(form) {
  return Object.fromEntries(new FormData(form).entries());
}

function setLoggedIn(user) {
  $("#auth").classList.add("hidden");
  $("#dashboard").classList.remove("hidden");

  const roleLabel = user.role === "admin" ? "администратор" : "студент";
  $("#userLabel").textContent = `${user.name} · ${roleLabel}`;

  $("#logoutBtn").classList.remove("hidden");
  $("#adminPanel").classList.toggle("hidden", user.role !== "admin");

  loadDashboard();
}

async function loadDashboard() {
  await Promise.all([loadCourses(), loadProgress()]);
}

function renderLessonRow(course, lesson) {
  const openButton = course.enrolled
    ? `<button type="button" data-lesson="${lesson.id}" data-course="${course.id}">Открыть</button>`
    : "";

  return `
    <div class="lesson">
      <span>${lesson.position}. ${escapeHtml(lesson.title)}</span>
      ${openButton}
    </div>
  `;
}

function renderCourseCard(course) {
  const lessonsHtml = course.lessons.length
    ? course.lessons.map((lesson) => renderLessonRow(course, lesson)).join("")
    : "<small>Уроки пока не добавлены</small>";

  const enrollButton = course.enrolled
    ? '<button type="button" class="ghost" disabled>Вы записаны</button>'
    : `<button type="button" data-enroll="${course.id}">Записаться на курс</button>`;

  return `
    <article class="course">
      <div class="teacher">${escapeHtml(course.teacher)}</div>
      <h3>${escapeHtml(course.title)}</h3>
      <p>${escapeHtml(course.description)}</p>
      <div class="lesson-list">${lessonsHtml}</div>
      ${enrollButton}
    </article>
  `;
}

async function loadCourses() {
  const list = await request("/courses");
  const root = $("#courses");
  root.innerHTML = list.map(renderCourseCard).join("");
}

async function enrollCourse(courseId) {
  try {
    await request(`/courses/${courseId}/enroll`, { method: "POST" });
    notify("Запись на курс оформлена");
    await loadDashboard();
  } catch (err) {
    notify(err.message);
  }
}

async function openLesson(courseId, lessonId) {
  try {
    const lesson = await request(`/courses/${courseId}/lessons/${lessonId}`);
    const isCompleted = Boolean(lesson.completed);

    const overlay = document.createElement("div");
    overlay.style.cssText =
      "position:fixed;inset:0;background:#10251fcc;display:grid;place-items:center;padding:20px;z-index:10";

    overlay.innerHTML = `
      <div style="background:white;border-radius:18px;padding:28px;max-width:600px;width:100%">
        <p class="eyebrow">УРОК</p>
        <h2>${escapeHtml(lesson.title)}</h2>
        <p style="line-height:1.8;color:#53615a;white-space:pre-wrap">${escapeHtml(lesson.content)}</p>
        <button type="button" id="completeLesson" ${isCompleted ? "disabled" : ""}>
          ${isCompleted ? "Урок завершён" : "Отметить как завершённый"}
        </button>
        <button type="button" id="closeLesson" class="ghost">Закрыть</button>
      </div>
    `;

    const closeModal = () => {
      document.removeEventListener("keydown", onKeyDown);
      overlay.remove();
    };

    const onKeyDown = (event) => {
      if (event.key === "Escape") {
        closeModal();
      }
    };

    document.addEventListener("keydown", onKeyDown);
    document.body.appendChild(overlay);

    overlay.addEventListener("click", (event) => {
      if (event.target === overlay) {
        closeModal();
      }
    });

    overlay.querySelector("#closeLesson").addEventListener("click", closeModal);

    overlay.querySelector("#completeLesson").addEventListener("click", async () => {
      try {
        await request(`/lessons/${lessonId}/complete`, { method: "POST" });
        closeModal();
        notify("Прогресс сохранён");
        await loadProgress();
      } catch (err) {
        notify(err.message);
      }
    });
  } catch (err) {
    notify(err.message);
  }
}

async function loadProgress() {
  const rows = await request("/progress");
  const container = $("#progress");

  if (!rows.length) {
    container.innerHTML = '<p class="sub">Пока нет записей на курсы. Выберите курс выше.</p>';
    return;
  }

  container.innerHTML = rows
    .map(
      (item) => `
        <div class="progress-item">
          <div class="progress-meta">
            <strong>${escapeHtml(item.course)}</strong>
            <span>${item.completed}/${item.total} · ${item.percent}%</span>
          </div>
          <div class="bar"><span style="width:${item.percent}%"></span></div>
        </div>
      `
    )
    .join("");
}

$("#courses").addEventListener("click", (event) => {
  const enrollBtn = event.target.closest("[data-enroll]");
  if (enrollBtn) {
    enrollCourse(enrollBtn.dataset.enroll);
    return;
  }

  const lessonBtn = event.target.closest("[data-lesson]");
  if (lessonBtn) {
    openLesson(lessonBtn.dataset.course, lessonBtn.dataset.lesson);
  }
});

// Авторизация и формы
$("#loginForm").addEventListener("submit", async (event) => {
  event.preventDefault();

  try {
    const data = await request("/login", {
      method: "POST",
      body: JSON.stringify(formData(event.target)),
    });

    token = data.token;
    localStorage.setItem(TOKEN_KEY, token);
    setLoggedIn(data);
  } catch (err) {
    notify(err.message);
  }
});

$("#registerForm").addEventListener("submit", async (event) => {
  event.preventDefault();

  try {
    await request("/register", {
      method: "POST",
      body: JSON.stringify(formData(event.target)),
    });

    notify("Аккаунт создан. Теперь выполните вход.");
    event.target.reset();
  } catch (err) {
    notify(err.message);
  }
});

$("#logoutBtn").addEventListener("click", async () => {
  try {
    await request("/logout", { method: "POST" });
  } catch {
    // Игнорируем ошибку выхода на сервере и очищаем сессию локально
  }

  localStorage.removeItem(TOKEN_KEY);
  token = null;
  location.reload();
});

$("#refreshBtn").addEventListener("click", () => {
  loadDashboard();
});

$("#courseForm").addEventListener("submit", async (event) => {
  event.preventDefault();

  try {
    const course = await request("/courses", {
      method: "POST",
      body: JSON.stringify(formData(event.target)),
    });

    notify(`Курс «${course.title}» создан`);
    event.target.reset();
    await loadCourses();
  } catch (err) {
    notify(err.message);
  }
});

if (token) {
  request("/me")
    .then(setLoggedIn)
    .catch(() => {
      localStorage.removeItem(TOKEN_KEY);
      token = null;
    });
}