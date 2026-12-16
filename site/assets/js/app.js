"use strict";

(function () {
  const screen = document.getElementById("screen");
  const screenContent = document.getElementById("screen-content");
  const nav = document.getElementById("bottom-nav");
  const dialog = document.getElementById("notice-dialog");
  const noticeMessage = document.getElementById("notice-message");
  const toast = document.getElementById("toast");

  const packages = {
    "3h": { label: "3 giờ", minutes: 180 },
    "6h": { label: "6 giờ", minutes: 360 },
    "12h": { label: "12 giờ", minutes: 720 },
    overnight: { label: "Qua đêm", minutes: 0 }
  };

  const rooms = [
    {
      id: "P101",
      name: "Studio Ban Công Rộng",
      category: "Studio Ban Công",
      description: "Tối đa 2 khách • Giường Queen • Bếp mini",
      image: "./assets/images/room-studio.png",
      prices: { "3h": 400000, "6h": 650000, "12h": 950000, overnight: 800000 }
    },
    {
      id: "P102",
      name: "Minimalist Cozy",
      category: "Minimalist Cozy",
      description: "Tối đa 2 khách • Giường Queen • Khóa PIN 6 số",
      image: "./assets/images/room-cozy.png",
      prices: { "3h": 360000, "6h": 580000, "12h": 850000, overnight: 720000 }
    },
    {
      id: "P201",
      name: "Deluxe Smart Suite",
      category: "Deluxe Smart Suite",
      description: "Tối đa 3 khách • Sofa & bàn làm việc",
      image: "./assets/images/room-cozy.png",
      prices: { "3h": 480000, "6h": 780000, "12h": 1150000, overnight: 960000 }
    }
  ];

  const state = {
    view: "search",
    selectedDate: null,
    selectedPackage: null,
    checkInTime: null,
    monthCursor: new Date(vietnamNow().getFullYear(), vietnamNow().getMonth(), 1)
  };

  const timeSlots = [
    { time: "12:00", note: "P101 sẵn sàng • P102 có khách đến 15:00 • P201 dọn đến 15:25" },
    { time: "15:15", note: "P101 và P102 mở đặt • P201 dọn đến 15:25" },
    { time: "15:25", note: "Cả ba phòng dự kiến sẵn sàng" },
    { time: "22:00", note: "Gói qua đêm • trả phòng lúc 11:00 hôm sau", overnightOnly: true }
  ];

  const weekdayNames = ["T2", "T3", "T4", "T5", "T6", "T7", "CN"];
  let toastTimer = 0;

  function vietnamNow() {
    const parts = new Intl.DateTimeFormat("en-US", {
      timeZone: "Asia/Ho_Chi_Minh",
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
      hourCycle: "h23"
    }).formatToParts(new Date());
    const values = {};
    parts.forEach(function (part) { if (part.type !== "literal") values[part.type] = Number(part.value); });
    return new Date(values.year, values.month - 1, values.day, values.hour, values.minute);
  }

  function localDateKey(date) {
    const year = date.getFullYear();
    const month = String(date.getMonth() + 1).padStart(2, "0");
    const day = String(date.getDate()).padStart(2, "0");
    return year + "-" + month + "-" + day;
  }

  function parseDateKey(value) {
    if (!value) return null;
    const parts = value.split("-").map(Number);
    return new Date(parts[0], parts[1] - 1, parts[2]);
  }

  function formatDate(value, withWeekday) {
    const date = parseDateKey(value);
    if (!date) return "";
    return new Intl.DateTimeFormat("vi-VN", withWeekday
      ? { weekday: "short", day: "2-digit", month: "2-digit", year: "numeric" }
      : { day: "2-digit", month: "2-digit", year: "numeric" }).format(date);
  }

  function formatMoney(amount) {
    return new Intl.NumberFormat("vi-VN").format(amount) + "đ";
  }

  function isToday(value) {
    return value === localDateKey(vietnamNow());
  }

  function setActiveTab(tab) {
    nav.querySelectorAll("[data-tab]").forEach(function (item) {
      const active = item.dataset.tab === tab;
      item.classList.toggle("is-active", active);
      if (active) item.setAttribute("aria-current", "page");
      else item.removeAttribute("aria-current");
    });
  }

  function showNotice(kind) {
    const messages = {
      support: "Thông tin liên hệ quản lý chưa được cấu hình cho bản công khai.",
      login: "Đăng nhập chưa kết nối máy chủ. Đừng nhập thông tin thật vào bản xem trước này.",
      room: "Nút chọn phòng chỉ minh họa giao diện. Trang này chưa tạo lượt đặt hoặc nhận thanh toán.",
      bookings: "Danh sách đặt phòng cần tài khoản và máy chủ Smart Homestay. Bản công khai không lưu dữ liệu.",
      account: "Trang tài khoản cần máy chủ Smart Homestay. Bản xem trước không yêu cầu thông tin cá nhân."
    };
    noticeMessage.textContent = messages[kind] || "Chức năng này chưa kết nối với hệ thống đặt phòng.";
    if (typeof dialog.showModal === "function") dialog.showModal();
    else window.alert(noticeMessage.textContent);
  }

  function showToast(message) {
    toast.textContent = message;
    toast.classList.add("is-visible");
    window.clearTimeout(toastTimer);
    toastTimer = window.setTimeout(function () { toast.classList.remove("is-visible"); }, 2600);
  }

  function packageButtons() {
    return Object.keys(packages).map(function (id) {
      const item = packages[id];
      const selected = state.selectedPackage === id;
      return '<button class="package-button' + (selected ? ' is-selected' : '') + '" type="button" data-package="' + id + '"' +
        (state.selectedDate ? "" : " disabled") + ' aria-pressed="' + String(selected) + '">' + item.label + "</button>";
    }).join("");
  }

  function hintText() {
    if (!state.selectedDate) {
      return '<p class="notice-title">Vui lòng chọn lịch để xem phòng trống</p><p class="notice-copy">Chọn ngày → chọn gói lưu trú → chọn giờ nhận phòng để xem giá và tình trạng phòng.</p>';
    }
    if (!state.selectedPackage) {
      return '<p class="notice-title">Chọn gói lưu trú</p><p class="notice-copy">Ngày nhận phòng ' + formatDate(state.selectedDate) + ' đã chọn. Tiếp tục chọn thời lượng lưu trú.</p>';
    }
    if (!state.checkInTime) {
      return '<p class="notice-title">Chọn giờ nhận phòng</p><p class="notice-copy">Chọn khung giờ phù hợp để xem tình trạng và giá minh họa của từng phòng.</p>';
    }
    return '<p class="notice-title">Lịch mẫu đã được chọn</p><p class="notice-copy">Giá và tình trạng phòng bên dưới chỉ dùng để xem thử giao diện, chưa lấy từ dữ liệu trực tiếp.</p>';
  }

  function emptyRoomCard(room) {
    let helper = "Chưa chọn lịch";
    if (state.selectedDate && !state.selectedPackage) helper = "Chọn gói lưu trú";
    if (state.selectedDate && state.selectedPackage && !state.checkInTime) helper = "Chọn giờ nhận phòng";
    return '<article class="room-card is-waiting" aria-label="Phòng ' + room.id + ', chưa chọn đủ lịch">' +
      '<div class="room-topline"><h3 class="room-name">Phòng ' + room.id + " — " + room.name + '</h3><span class="room-status">Chờ chọn lịch</span></div>' +
      '<p class="room-description">' + room.description + '</p>' +
      '<div class="room-empty-row"><span class="room-empty-text">' + helper + '</span><span class="room-empty-action">Xem phòng</span></div>' +
      '</article>';
  }

  function roomAvailability(room, time) {
    if (!isToday(state.selectedDate) || time === "22:00" || time === "15:25") {
      return { available: true, label: "Sẵn sàng", short: "Sẵn sàng" };
    }
    if (time === "12:00") {
      if (room.id === "P102") return { available: false, label: "Có khách đến 15:00 • Đặt từ 15:15", short: "Đặt từ 15:15" };
      if (room.id === "P201") return { available: false, label: "Đang dọn đến 15:25 • Đặt từ 15:25", short: "Đặt từ 15:25" };
    }
    if (time === "15:15" && room.id === "P201") {
      return { available: false, label: "Đang dọn đến 15:25 • Đặt từ 15:25", short: "Đặt từ 15:25" };
    }
    return { available: true, label: "Sẵn sàng", short: "Sẵn sàng" };
  }

  function endTime() {
    if (state.selectedPackage === "overnight") return { time: "11:00", dayOffset: 1 };
    const parts = state.checkInTime.split(":").map(Number);
    const total = (parts[0] * 60) + parts[1] + packages[state.selectedPackage].minutes;
    return {
      time: String(Math.floor((total % 1440) / 60)).padStart(2, "0") + ":" + String(total % 60).padStart(2, "0"),
      dayOffset: Math.floor(total / 1440)
    };
  }

  function checkoutLabel() {
    const result = endTime();
    const date = parseDateKey(state.selectedDate);
    date.setDate(date.getDate() + result.dayOffset);
    return result.time + " (" + new Intl.DateTimeFormat("vi-VN", { day: "2-digit", month: "2-digit" }).format(date) + ")";
  }

  function resultRoomCard(room) {
    const availability = roomAvailability(room, state.checkInTime);
    const price = room.prices[state.selectedPackage];
    const statusClass = availability.available ? "" : " is-busy";
    const availabilityText = availability.available ? availability.label : availability.short;
    const buttonLabel = availability.available ? "Chọn " + room.id + " →" : "Chờ đến " + availability.short.replace("Đặt từ ", "");
    return '<article class="room-card' + (availability.available ? "" : " is-waiting") + '" aria-label="Phòng ' + room.id + '">' +
      '<div class="room-topline"><span class="room-status">' + room.category + '</span><span class="room-status' + statusClass + '">' + availabilityText + '</span></div>' +
      '<div class="room-result-row"><img class="room-image" src="' + room.image + '" alt="Ảnh minh họa phòng ' + room.id + '" width="58" height="58">' +
      '<div class="room-result-main"><h3 class="room-name">Phòng ' + room.id + " — " + room.name + '</h3><p class="room-description">' + room.description + '</p></div></div>' +
      '<div class="room-bottom-row"><div><p class="room-price">' + formatMoney(price) + '</p><p class="room-deposit">Cọc 50% ' + formatMoney(price / 2) + '</p></div>' +
      '<button class="room-select" type="button" data-room="' + room.id + '"' + (availability.available ? "" : " disabled") + '>' + buttonLabel + '</button></div>' +
      '</article>';
  }

  function renderSearch(preserveScroll) {
    const oldScroll = screen.scrollTop;
    const dateLabel = state.selectedDate ? formatDate(state.selectedDate, true) : "Chọn ngày (dd/mm/yyyy)";
    const timeLabel = state.checkInTime || (state.selectedDate && state.selectedPackage ? "Chọn giờ nhận phòng" : "Chưa chọn (chọn ngày và gói trước)");
    const canSeeResults = Boolean(state.selectedDate && state.selectedPackage && state.checkInTime);
    const roomsMarkup = rooms.map(canSeeResults ? resultRoomCard : emptyRoomCard).join("");
    const resultHero = canSeeResults
      ? '<section class="results-hero"><div><h2>Tìm phòng</h2><p>Theo giờ hoặc qua đêm</p></div><img src="./assets/images/room-studio.png" alt="Ảnh minh họa phòng nghỉ" width="112" height="74"></section>'
      : "";
    const tripLine = canSeeResults
      ? '<div class="trip-line"><span>Nhận <strong>' + state.checkInTime + '</strong></span><span aria-hidden="true">→</span><span>Trả <strong>' + checkoutLabel() + '</strong></span></div>'
      : "";

    screenContent.innerHTML = '<div class="screen-content-inner content-stack">' +
      resultHero +
      '<section class="filter-card" aria-label="Chọn lịch nhận phòng">' +
        '<div class="filter-step"><label class="field-label">1. Ngày nhận phòng</label>' +
          '<button class="date-button' + (state.selectedDate ? "" : " is-empty") + '" type="button" data-open-calendar aria-haspopup="true">' +
            '<span class="field-value">' + dateLabel + '</span><span aria-hidden="true">⌄</span></button></div>' +
        '<div class="filter-step"><span class="field-label">2. Gói lưu trú</span><div class="package-grid">' + packageButtons() + '</div></div>' +
        '<div class="filter-step"><label class="field-label">3. Giờ nhận phòng</label>' +
          '<button class="time-button" type="button" data-open-times' + (state.selectedDate && state.selectedPackage ? "" : " disabled") + ' aria-haspopup="true">' +
            '<span class="field-value">' + timeLabel + '</span><span aria-hidden="true">⌄</span></button></div>' +
        tripLine +
      '</section>' +
      '<section class="notice-card' + (canSeeResults ? " is-complete" : "") + '" role="status" aria-live="polite">' + hintText() + '</section>' +
      '<h2 class="room-heading">' + (canSeeResults ? "Phòng theo khung giờ đã chọn" : "Danh sách phòng") + '</h2>' +
      (canSeeResults ? '<p class="data-note">Tình trạng phòng và giá là dữ liệu minh họa • Giờ Việt Nam (UTC+7).</p>' : "") +
      '<section class="room-list" aria-label="Danh sách phòng">' + roomsMarkup + '</section>' +
      '<p class="demo-disclaimer">Bản xem trước công khai. Không có đặt phòng hoặc thanh toán thật. Vui lòng không nhập thông tin cá nhân.</p>' +
      '</div>';

    setActiveTab("search");
    if (preserveScroll) requestAnimationFrame(function () { screen.scrollTop = oldScroll; });
    else screen.scrollTop = 0;
  }

  function renderCalendar() {
    const now = vietnamNow();
    const monthStart = new Date(state.monthCursor.getFullYear(), state.monthCursor.getMonth(), 1);
    const offset = (monthStart.getDay() + 6) % 7;
    const dayCount = new Date(monthStart.getFullYear(), monthStart.getMonth() + 1, 0).getDate();
    const todayKey = localDateKey(now);
    const currentMonthStart = new Date(now.getFullYear(), now.getMonth(), 1);
    const monthLabel = new Intl.DateTimeFormat("vi-VN", { month: "long", year: "numeric" }).format(monthStart);
    let dayMarkup = "";

    for (let blank = 0; blank < offset; blank += 1) dayMarkup += '<span class="day-blank" aria-hidden="true"></span>';
    for (let day = 1; day <= dayCount; day += 1) {
      const date = new Date(monthStart.getFullYear(), monthStart.getMonth(), day);
      const key = localDateKey(date);
      const isPast = key < todayKey;
      const classes = ["day-button"];
      if (key === todayKey) classes.push("is-today");
      if (key === state.selectedDate) classes.push("is-selected");
      dayMarkup += '<button class="' + classes.join(" ") + '" type="button" data-day="' + key + '"' +
        (isPast ? " disabled" : "") + ' aria-label="' + formatDate(key, true) + '"' + (key === state.selectedDate ? ' aria-pressed="true"' : "") + '>' + day + '</button>';
    }
    const weekdays = weekdayNames.map(function (name) { return "<span>" + name + "</span>"; }).join("");
    screenContent.innerHTML = '<div class="calendar-screen">' +
      '<p class="screen-eyebrow">Tìm phòng</p><h1 class="screen-title">Chọn ngày nhận phòng</h1>' +
      '<section class="calendar-card" aria-label="Lịch chọn ngày">' +
        '<div class="calendar-month-row"><button class="month-change" type="button" data-month="previous" aria-label="Tháng trước"' + (monthStart <= currentMonthStart ? " disabled" : "") + '>‹</button>' +
          '<h2 class="month-title">' + monthLabel + '</h2><button class="month-change" type="button" data-month="next" aria-label="Tháng sau">›</button></div>' +
        '<div class="weekday-grid" aria-hidden="true">' + weekdays + '</div>' +
        '<div class="days-grid">' + dayMarkup + '</div>' +
        '<div class="calendar-legend"><span class="legend-today">□ ' + now.getDate() + ': Hôm nay</span>' +
          '<span class="legend-selected">■' + (state.selectedDate ? " " + parseDateKey(state.selectedDate).getDate() + ": Đã chọn" : " Ngày đã chọn") + '</span>' +
          '<span>Ngày đã qua</span></div>' +
      '</section>' +
      '<p class="calendar-help">Theo giờ Việt Nam (UTC+7). Chọn một ngày từ hôm nay trở đi. Ngày đã qua được khóa để tránh chọn nhầm lịch.</p>' +
      '<button class="back-button" type="button" data-back-search>← Quay lại tìm phòng</button>' +
      '</div>';
    screen.scrollTop = 0;
    setActiveTab("search");
  }

  function timeIsPast(time) {
    if (!isToday(state.selectedDate)) return false;
    const parts = time.split(":").map(Number);
    const now = vietnamNow();
    return (parts[0] * 60 + parts[1]) < (now.getHours() * 60 + now.getMinutes());
  }

  function renderTimes() {
    const selectedDate = formatDate(state.selectedDate, true);
    const slots = timeSlots.filter(function (slot) {
      return state.selectedPackage === "overnight" ? slot.overnightOnly : !slot.overnightOnly;
    });
    const options = slots.map(function (slot) {
      const past = timeIsPast(slot.time);
      return '<button class="time-option' + (state.checkInTime === slot.time ? " is-selected" : "") + '" type="button" data-time="' + slot.time + '"' +
        (past ? " disabled" : "") + '><strong>' + slot.time + '</strong><span>' + (past ? "Giờ này đã qua hôm nay" : slot.note) + '</span></button>';
    }).join("");
    screenContent.innerHTML = '<div class="time-screen">' +
      '<p class="screen-eyebrow">Bộ lọc tìm phòng</p><h1 class="screen-title">Chọn giờ nhận phòng</h1>' +
      '<section class="time-card" aria-label="Danh sách giờ nhận phòng">' +
        '<h2 class="time-card-title">Chọn giờ Check-in • ' + selectedDate + '</h2>' +
        '<div class="time-options">' + options + '</div>' +
      '</section>' +
      '<p class="time-explanation">Mốc giờ và tình trạng phòng là dữ liệu minh họa. Ngày bạn đã chọn là ' + selectedDate + '.</p>' +
      '<button class="back-button" type="button" data-back-search>← Quay lại tìm phòng</button>' +
      '</div>';
    screen.scrollTop = 0;
    setActiveTab("search");
  }

  function render(preserveScroll) {
    if (state.view === "calendar") renderCalendar();
    else if (state.view === "times") renderTimes();
    else renderSearch(Boolean(preserveScroll));
  }

  screen.addEventListener("click", function (event) {
    const target = event.target.closest("button");
    if (!target) return;

    if (target.hasAttribute("data-open-calendar")) {
      const selected = parseDateKey(state.selectedDate);
      const vietnam = vietnamNow();
      state.monthCursor = state.selectedDate ? new Date(selected.getFullYear(), selected.getMonth(), 1) : new Date(vietnam.getFullYear(), vietnam.getMonth(), 1);
      state.view = "calendar";
      render();
      return;
    }
    if (target.dataset.month === "previous" || target.dataset.month === "next") {
      const direction = target.dataset.month === "next" ? 1 : -1;
      state.monthCursor = new Date(state.monthCursor.getFullYear(), state.monthCursor.getMonth() + direction, 1);
      renderCalendar();
      return;
    }
    if (target.dataset.day) {
      state.selectedDate = target.dataset.day;
      state.selectedPackage = null;
      state.checkInTime = null;
      state.view = "search";
      render();
      showToast("Đã chọn ngày " + formatDate(state.selectedDate) + ". Hãy chọn gói lưu trú.");
      return;
    }
    if (target.hasAttribute("data-back-search")) {
      state.view = "search";
      render();
      return;
    }
    if (target.dataset.package) {
      if (!state.selectedDate) {
        showToast("Hãy chọn ngày nhận phòng trước.");
        return;
      }
      state.selectedPackage = target.dataset.package;
      state.checkInTime = null;
      renderSearch(true);
      return;
    }
    if (target.hasAttribute("data-open-times")) {
      if (!state.selectedDate || !state.selectedPackage) return;
      state.view = "times";
      render();
      return;
    }
    if (target.dataset.time) {
      state.checkInTime = target.dataset.time;
      state.view = "search";
      render();
      showToast("Đã chọn giờ nhận phòng " + state.checkInTime + ".");
      return;
    }
    if (target.dataset.room) showNotice("room");
  });

  nav.addEventListener("click", function (event) {
    const target = event.target.closest("[data-tab]");
    if (!target) return;
    if (target.dataset.tab === "search") {
      state.view = "search";
      render();
    } else {
      showNotice(target.dataset.tab);
    }
  });

  document.addEventListener("click", function (event) {
    const target = event.target.closest("[data-notice]");
    if (target) showNotice(target.dataset.notice);
  });

  render();
})();
