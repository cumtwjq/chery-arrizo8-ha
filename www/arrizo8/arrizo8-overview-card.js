/* Arrizo 8 owner dashboard v1.1.0. No network calls to Chery; reads HA state only. */
// Fill these two values in your private HA copy only. Never publish the filled file.
const AMAP_KEY = ""; // 高德开放平台：Web 端（JS API）Key
const AMAP_SECURITY_CODE = ""; // 同一个 Key 对应的安全密钥 securityJsCode
// Keep the map-type previews in this file so uploading only the JS cannot leave broken images.
const STANDARD_THUMB_SVG = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="100%" height="100%"><rect width="64" height="64" fill="#f4f6f3"/><path d="M-4 16h72M-4 47h72M16-4v72M49-4v72" stroke="#fff" stroke-width="9"/><path d="M-4 16h72M16-4v72" stroke="#ffd86d" stroke-width="4"/><path d="M49-4v72M-4 47h72" stroke="#c8d9e4" stroke-width="2"/><path d="M34 15c-6.8 0-12 5.2-12 12 0 8.4 12 22 12 22s12-13.6 12-22c0-6.8-5.2-12-12-12Z" fill="#f45158" stroke="#fff" stroke-width="2"/><circle cx="34" cy="27" r="4.5" fill="#fff"/></svg>`;
const SATELLITE_THUMB_SVG = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="100%" height="100%"><defs><filter id="grain"><feTurbulence type="fractalNoise" baseFrequency=".2" numOctaves="3" seed="8"/><feColorMatrix type="saturate" values=".3"/><feComponentTransfer><feFuncA type="linear" slope=".25"/></feComponentTransfer></filter><linearGradient id="ground" x2="1" y2="1"><stop stop-color="#385932"/><stop offset=".5" stop-color="#78895a"/><stop offset="1" stop-color="#3d5e3b"/></linearGradient></defs><rect width="64" height="64" fill="url(#ground)"/><path d="M0 5 18 0 29 12 17 24 0 18ZM32 0h32v21L47 29 27 14ZM0 27l16-4 15 18L9 60 0 55ZM36 32 64 22v42H18Z" fill="#526f40"/><path d="M-4 48 16 30 30 37 65 18M28-5 37 23 20 67" fill="none" stroke="#b5ae88" stroke-width="6"/><path d="M-4 48 16 30 30 37 65 18M28-5 37 23 20 67" fill="none" stroke="#ded9b2" stroke-width="2"/><path d="m1 9 11-4 8 9-10 6Zm43 30 13-6 8 9-9 13-13-4ZM0 53l12-5 8 8-6 9H0Z" fill="#929a66" opacity=".8"/><rect width="64" height="64" filter="url(#grain)" opacity=".6"/></svg>`;

let amapLibraryPromise;
const loadAmap = (key, securityCode) => {
  if (!key || !securityCode) return Promise.reject(new Error("未填写高德 Key 和安全密钥"));
  if (!amapLibraryPromise) {
    window._AMapSecurityConfig = { securityJsCode: securityCode };
    amapLibraryPromise = new Promise((resolve, reject) => {
      if (window.AMapLoader) { resolve(window.AMapLoader); return; }
      const script = document.createElement("script");
      script.src = "https://webapi.amap.com/loader.js";
      script.async = true;
      script.onload = () => resolve(window.AMapLoader);
      script.onerror = () => reject(new Error("高德 JS 地图加载失败"));
      document.head.append(script);
    }).then((loader) => {
      if (!loader?.load) throw new Error("高德 JS 地图加载器不可用");
      return loader.load({ key, version: "2.0", plugins: ["AMap.Geocoder"] });
    }).catch((error) => { amapLibraryPromise = null; throw error; });
  }
  return amapLibraryPromise;
};
const FIELD_LABELS = {
  reportTime: "车辆上报时间",
  fetchTime: "HA 上次成功读取时间",
  expiry: "登录凭证到期时间",
  range: "剩余续航",
  fuel: "剩余油量",
  odometer: "总里程",
  consumption: "平均油耗",
  lock: "车锁状态",
  frontLeftDoor: "左前门",
  frontRightDoor: "右前门",
  backLeftDoor: "左后门",
  backRightDoor: "右后门",
  trunk: "后备厢门",
  hood: "机盖",
  frontLeftWindow: "左前车窗",
  frontRightWindow: "右前车窗",
  backLeftWindow: "左后车窗",
  backRightWindow: "右后车窗",
  sunroof: "天窗状态",
  air: "空调状态",
  engine: "发动机状态",
  leftTemp: "左侧空调温度",
  rightTemp: "右侧空调温度",
  frontLeftPressure: "左前胎压",
  frontRightPressure: "右前胎压",
  backLeftPressure: "左后胎压",
  backRightPressure: "右后胎压",
  location: "位置",
};

const DOORS = ["frontLeftDoor", "frontRightDoor", "backLeftDoor", "backRightDoor", "trunk"];
const WINDOWS = ["frontLeftWindow", "frontRightWindow", "backLeftWindow", "backRightWindow"];
// Coordinates are measured against the original 1200 px wide, 1520 px tall car viewport.
// Open/Close in the asset names describes the DOOR position, not the glass state.
// Glass1 matches the sedan/1_***** car images. Closed windows need no overlay.
const WINDOW_ART = {
  frontLeftWindow: { side: "leftFront", door: "frontLeftDoor", closedDoor: [342, 465, 54], openDoor: [85, 465, 256] },
  frontRightWindow: { side: "rightFront", door: "frontRightDoor", closedDoor: [805, 465, 54], openDoor: [850, 465, 250] },
  backLeftWindow: { side: "leftBack", door: "backLeftDoor", closedDoor: [342, 795, 52], openDoor: [0, 795, 276] },
  backRightWindow: { side: "rightBack", door: "backRightDoor", closedDoor: [810, 795, 50], openDoor: [865, 795, 275] },
};
const UNKNOWN = new Set(["unknown", "unavailable", "none", "null", ""]);
const esc = (value) => String(value ?? "").replace(/[&<>"']/g, (char) =>
  ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[char]);

// The tracker exposes WGS-84 for HA maps; Amap's map uses GCJ-02 in China.
// Outside China the coordinates remain unchanged.
const amapPosition = (latitude, longitude) => {
  if (latitude < 3.86 || latitude > 53.55 || longitude < 73.66 || longitude > 135.05) {
    return [latitude, longitude];
  }
  const pi = Math.PI;
  const x = longitude - 105;
  const y = latitude - 35;
  let latOffset = -100 + 2 * x + 3 * y + 0.2 * y * y + 0.1 * x * y + 0.2 * Math.sqrt(Math.abs(x));
  latOffset += (20 * Math.sin(6 * x * pi) + 20 * Math.sin(2 * x * pi)) * 2 / 3;
  latOffset += (20 * Math.sin(y * pi) + 40 * Math.sin(y / 3 * pi)) * 2 / 3;
  latOffset += (160 * Math.sin(y / 12 * pi) + 320 * Math.sin(y * pi / 30)) * 2 / 3;
  let lonOffset = 300 + x + 2 * y + 0.1 * x * x + 0.1 * x * y + 0.1 * Math.sqrt(Math.abs(x));
  lonOffset += (20 * Math.sin(6 * x * pi) + 20 * Math.sin(2 * x * pi)) * 2 / 3;
  lonOffset += (20 * Math.sin(x * pi) + 40 * Math.sin(x / 3 * pi)) * 2 / 3;
  lonOffset += (150 * Math.sin(x / 12 * pi) + 300 * Math.sin(x / 30 * pi)) * 2 / 3;
  const rad = latitude * pi / 180;
  const magic = 1 - 0.006693421622965943 * Math.sin(rad) ** 2;
  const root = Math.sqrt(magic);
  const gcjLatitude = latitude + latOffset * 180 /
    ((6378245 * (1 - 0.006693421622965943) / (magic * root)) * pi);
  const gcjLongitude = longitude + lonOffset * 180 /
    ((6378245 / root * Math.cos(rad)) * pi);
  return [gcjLatitude, gcjLongitude];
};
const amapUrl = (latitude, longitude, zoom = 16) => {
  const [mapLat, mapLon] = amapPosition(latitude, longitude);
  const params = new URLSearchParams({ lng: mapLon.toFixed(6), lat: mapLat.toFixed(6),
    name: "车辆位置", zoom: String(zoom), platform: "pc", src: "arrizo8-ha" });
  return `https://www.amap.com/ssr/embed/place?${params}`;
};

class Arrizo8OverviewCard extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._config = {};
    this._resolved = {};
    this._locationDialog = null;
    this._previousStates = null;
    this._addressCache = null;
    this._addressLookup = null;
  }

  setConfig(config) {
    this._config = { image_base: "/local/arrizo8", entities: {}, ...config };
    this._resolved = {};
    this._previousStates = null;
    this._addressCache = null;
    if (this._hass) this._render();
  }

  _amapCredentials() {
    return {
      key: this._config.amap_key || AMAP_KEY,
      securityCode: this._config.amap_security_code || AMAP_SECURITY_CODE,
    };
  }

  _hasAmapCredentials() {
    const { key, securityCode } = this._amapCredentials();
    return Boolean(key && securityCode);
  }

  set hass(value) {
    this._hass = value;
    if (!this._config || !value) return;
    const states = [
      ...Object.keys(FIELD_LABELS).map((key) => this._state(key)),
      ...["lock_control", "window_control", "find_car_control", "climate_control", "windows_close_control", "sunroof_close_control", "engine_start_control"].map((key) => this._controlEntity(key)?.state),
    ];
    if (this._previousStates?.every((state, index) => state === states[index])) return;
    this._previousStates = states;
    this._render();
  }

  disconnectedCallback() { this._locationDialog?.remove(); this._locationDialog = null; }

  getCardSize() { return 12; }

  _find(key) {
    const direct = this._config.entities?.[key];
    if (direct) return this._hass.states[direct] ? direct : null;
    if (this._resolved[key] && this._hass.states[this._resolved[key]]) return this._resolved[key];
    const label = FIELD_LABELS[key];
    const domain = key === "location" ? "device_tracker." : "sensor.";
    const candidates = Object.entries(this._hass.states).filter(([id, state]) => {
      if (!id.startsWith(domain)) return false;
      const name = state.attributes.friendly_name || "";
      if (!name.includes("艾瑞泽8")) return false;
      return new RegExp("(?:^|\\s)(?:\\d{2}\\s*)?" + label.replace(/[.*+?^$\{\}()|[\]\\]/g, "\\$&") + "$").test(name);
    });
    if (candidates.length === 1) {
      this._resolved[key] = candidates[0][0];
      return candidates[0][0];
    }
    if (key === "location") {
      // The tracker can be renamed in HA. Its integration entity id is a safer
      // fallback than silently ignoring a click when the friendly name changes.
      const trackers = Object.entries(this._hass.states).filter(([id, state]) =>
        id.startsWith("device_tracker.") &&
        Number.isFinite(Number(state.attributes.latitude)) &&
        Number.isFinite(Number(state.attributes.longitude)));
      const matches = [
        trackers.filter(([id, state]) => /arrizo.?8|chery|airuize/i.test(id) || /艾瑞泽8|奇瑞汽车/.test(state.attributes.friendly_name || "")),
        trackers.filter(([, state]) => /(?:^|\s)(?:\d{2}\s*)?位置$/.test(state.attributes.friendly_name || "")),
      ];
      for (const group of matches) if (group.length === 1) {
        this._resolved[key] = group[0][0];
        return group[0][0];
      }
    }
    return null;
  }

  _state(key) {
    const entity = this._find(key);
    return entity ? this._hass.states[entity] : null;
  }

  _controlEntity(key) {
    const id = this._config.entities?.[key];
    if (id) return this._hass.states[id] ? { id, state: this._hass.states[id] } : null;
    const names = {
      lock_control: ["switch.", "车锁（解锁为开）"],
      window_control: ["switch.", "全部车窗（任一开启为开）"],
      find_car_control: ["button.", "寻车闪灯"],
      climate_control: ["climate.", "智能空调（实验）"],
      windows_close_control: ["button.", "全部车窗关闭（实验）"],
      sunroof_close_control: ["button.", "关闭天窗（实验）"],
      engine_start_control: ["button.", "远程启动发动机（实验）"],
    };
    const [domain, label] = names[key] || [];
    if (!domain) return null;
    const matches = Object.entries(this._hass.states).filter(([entityId, state]) =>
      entityId.startsWith(domain) &&
      (state.attributes.friendly_name || "").includes("艾瑞泽8") &&
      (state.attributes.friendly_name || "").endsWith(label));
    return matches.length === 1 ? { id: matches[0][0], state: matches[0][1] } : null;
  }

  async _runControl(key, label, service) {
    const target = this._controlEntity(key);
    if (!target || ["unavailable", "unknown"].includes(target.state.state)) return;
    if (!window.confirm(`确定${label}？请先确认车辆周围安全。`)) return;
    try {
      await this._hass.callService(target.id.split(".")[0], service, { entity_id: target.id });
    } catch (error) {
      window.alert(`${label}未获确认，请在奇瑞 App 核对车辆状态。`);
    }
  }

  _value(key) {
    const value = this._state(key)?.state;
    return value && !UNKNOWN.has(String(value).toLowerCase()) ? value : null;
  }

  _number(key) {
    const value = this._value(key);
    if (value == null) return null;
    const number = Number(value);
    return Number.isFinite(number) ? number : null;
  }

  _status(key) {
    const value = this._value(key);
    return value == null ? "未知" : String(value);
  }

  _open(key) {
    const status = this._status(key);
    if (status === "未知") return null;
    if (["开启", "已解锁", "运行", "通风", "完全开启", "翘起"].includes(status)) return true;
    if (["关闭", "已锁", "熄火"].includes(status)) return false;
    return null;
  }

  _summary(keys) {
    const values = keys.map((key) => this._open(key));
    const open = values.filter((value) => value === true).length;
    const unknown = values.filter((value) => value === null).length;
    if (open) return `开启 ${open} 处${unknown ? " · 部分未知" : ""}`;
    if (unknown) return "状态未知";
    return "已关";
  }

  _reading(key, unit = "") {
    const number = this._number(key);
    return number == null ? "—" : `${Math.round(number).toLocaleString("zh-CN")}${unit}`;
  }

  _date(key) {
    const value = this._value(key);
    if (!value) return "暂无";
    // HA timestamp entities include a timezone offset; format them in the
    // browser's local timezone, just as HA's entity display does.
    if (/^\d{4}-\d\d-\d\d[ T]\d\d:\d\d/.test(value) &&
        !/(?:Z|[+-]\d{2}(?::?\d{2})?)$/i.test(value)) {
      return value.slice(0, 16).replace("T", " ");
    }
    const date = new Date(value);
    if (Number.isNaN(date.getTime())) return String(value).slice(0, 20);
    return new Intl.DateTimeFormat("zh-CN", {
      year: "numeric", month: "2-digit", day: "2-digit",
      hour: "2-digit", minute: "2-digit", hour12: false,
    }).format(date);
  }

  _carImage() {
    const values = DOORS.map((key) => this._open(key));
    const unknown = values.some((value) => value === null);
    const bits = values.map((value) => value === true ? "1" : "0").join("");
    return { url: `${this._config.image_base}/status/sedan/1_${bits}.png`, unknown, bits };
  }

  _pressure(position) {
    const pressure = this._number(position + "Pressure");
    return pressure == null
      ? '<div class="tyre-val"><strong>—</strong></div>'
      : `<div class="tyre-val"><strong>${Math.round(pressure)}<span>kPa</span></strong></div>`;
  }

  _windowLayers(imgBase) {
    return WINDOWS.map((key) => {
      const art = WINDOW_ART[key];
      const doorOpen = this._open(art.door);
      if (doorOpen === null) return "";
      if (this._open(key) !== true) return "";
      const [x, y, width] = doorOpen ? art.openDoor : art.closedDoor;
      const filename = `${art.side}${doorOpen ? "Open" : "Close"}Glass1.png`;
      return `<img class="window-layer"
        src="${imgBase}/status/overlays/${filename}"
        style="left:${(x / 1200 * 100).toFixed(3)}%;top:${(y / 1520 * 100).toFixed(3)}%;width:${(width / 1200 * 100).toFixed(3)}%"
        alt="">`;
    }).join("");
  }

  _render() {
    if (!this._hass || !this.shadowRoot) return;
    const car = this._carImage();
    const fuel = this._number("fuel");
    const fuelWidth = fuel == null ? 0 : Math.max(0, Math.min(100, fuel));
    const lock = this._status("lock");
    const temp = this._number("leftTemp") ?? this._number("rightTemp");
    const air = this._status("air");
    const imgBase = esc(this._config.image_base);
    const hoodOpen = this._open("hood");
    const sunroofState = this._status("sunroof");
    const sunroofImage = sunroofState === "开启" ? "1_T6.png" :
      sunroofState === "翘起" ? "1_T1.png" : null;
    const location = this._state("location")?.attributes || {};
    const previewUrl = Number.isFinite(location.latitude) && Number.isFinite(location.longitude)
      ? amapUrl(location.latitude, location.longitude, 15) : null;
    this.shadowRoot.innerHTML = `
      <style>${Arrizo8OverviewCard.css}</style>
      <ha-card>
        <div class="canvas" style="--sky:url('${imgBase}/backgrounds/car_position_0.png')">
          <div class="left-column">
          <div class="header">
            <div class="eyebrow">艾瑞泽8 <span>2022款 雅</span></div>
            <div class="topline">
              <div><div class="range">${this._reading("range")}<small> km</small></div></div>
              <button class="lock ${lock === "已解锁" ? "unlocked" : ""}" id="lock-control" ${this._controlEntity("lock_control") && ["已锁", "已解锁"].includes(lock) ? "" : "disabled"} title="点击切换车锁">${esc(lock)}</button>
            </div>
            <div class="fuelrow"><span>油 ${this._reading("fuel", "%")}</span><div class="fuelbar"><i style="width:${fuelWidth}%"></i></div></div>
          </div>

          <div class="vehicle">
            <div class="tyres left">
              ${this._pressure("frontLeft")}
              ${this._pressure("backLeft")}
            </div>
            <div class="car-frame">
              <img class="car" src="${esc(car.url)}" alt="车辆俯视图，车门及后备厢按状态切换">
              ${sunroofImage ? `<img class="roof-layer" src="${imgBase}/status/sedan/${sunroofImage}" alt="">` : ""}
              ${this._windowLayers(imgBase)}
              <span class="tire-mark fl"></span><span class="tire-mark fr"></span>
              <span class="tire-mark bl"></span><span class="tire-mark br"></span>
              ${hoodOpen === true ? `<img class="hood-layer" src="${imgBase}/status/overlays/frontEngineUrl1.png" alt="机盖开启">` : ""}
            </div>
            <div class="tyres right">
              ${this._pressure("frontRight")}
              ${this._pressure("backRight")}
            </div>
          </div>
          ${car.unknown ? '<div class="image-note">部分车门状态未知，对应车窗图层暂不显示</div>' : ""}
          </div>

          <div class="right-column">
          <div class="info-pair">
            <div class="glass-panel climate ${this._controlEntity("climate_control") ? "climate-action" : ""}" id="climate-panel" ${this._controlEntity("climate_control") ? 'role="button" tabindex="0" aria-label="打开空调控制"' : ""}>
              <div class="panel-label"><span class="icon">✳</span> 智能空调</div>
              <div class="panel-main">${esc(air)} ${temp == null ? "" : `<span>· ${Math.round(temp)}°C</span>`}</div>
              <div class="panel-sub">${this._controlEntity("climate_control") ? '点击设置温度和开关（实验）' : '仅显示车况'}</div>
            </div>
            <div class="glass-panel location" id="location-panel" role="button" tabindex="0" aria-label="打开车辆地图">
               <div class="map-host" style="background-image:url('${imgBase}/backgrounds/map-preview.svg')" aria-hidden="true">
                 ${previewUrl ? `<iframe class="map-preview-frame" src="${esc(previewUrl)}" title="车辆位置和街道预览" loading="lazy" tabindex="-1" referrerpolicy="strict-origin-when-cross-origin"></iframe>` : ""}
               </div>
               ${previewUrl ? `<div class="location-address"><span>车辆位置</span><strong id="location-address">${this._hasAmapCredentials() ? "正在获取街道…" : "请配置高德 Key 以显示街道"}</strong></div>` : ""}
              <span class="map-nav" aria-hidden="true"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="m21 3-8.2 18-2.2-7.6L3 11.2 21 3Z"/><path d="m10.6 13.4 4.3-4.3"/></svg></span>
            </div>
          </div>

          <div class="timestamps">
            <div><span>车辆上报</span><strong>${esc(this._date("reportTime"))}</strong></div>
            <div><span>登录凭证到期</span><strong>${esc(this._date("expiry"))}</strong></div>
          </div>

          <div class="glass-panel status-panel">
            <div class="status-heading"><div class="section-heading">车辆状态</div>${this._controlEntity("find_car_control") ? '<button class="find-car-action" id="find-car-control">寻车闪灯</button>' : ""}</div>
            <div class="status-grid">
              <div class="${this._controlEntity("lock_control") && ["已锁", "已解锁"].includes(lock) ? "status-action" : ""}" id="lock-status" ${this._controlEntity("lock_control") && ["已锁", "已解锁"].includes(lock) ? 'role="button" tabindex="0" aria-label="切换车锁"' : ""}><span>车锁</span><strong>${esc(lock)}</strong></div>
              <div><span>车门</span><strong>${esc(this._summary(DOORS.slice(0, 4)))}</strong></div>
              <div class="${this._controlEntity("window_control") && this._summary(WINDOWS) !== "状态未知" ? "window-action" : ""}" id="windows-status" ${this._controlEntity("window_control") && this._summary(WINDOWS) !== "状态未知" ? 'role="button" tabindex="0" aria-label="切换全部车窗"' : ""}><span>车窗</span><strong>${esc(this._summary(WINDOWS))}</strong></div>
              <div class="${this._controlEntity("sunroof_close_control") && this._open("sunroof") === true ? "status-action" : ""}" id="sunroof-status" ${this._controlEntity("sunroof_close_control") && this._open("sunroof") === true ? 'role="button" tabindex="0" aria-label="关闭天窗"' : ""}><span>天窗</span><strong>${esc(this._status("sunroof"))}</strong></div>
              <div><span>后备厢</span><strong>${esc(this._status("trunk"))}</strong></div>
              <div><span>前车盖</span><strong>${esc(this._status("hood"))}</strong></div>
              <div class="${this._controlEntity("engine_start_control") && this._open("engine") === false ? "status-action" : ""}" id="engine-status" ${this._controlEntity("engine_start_control") && this._open("engine") === false ? 'role="button" tabindex="0" aria-label="远程启动发动机"' : ""}><span>发动机</span><strong>${esc(this._status("engine"))}</strong></div>
            </div>
          </div>

          <div class="glass-panel metrics">
            <div><span>总行驶里程</span><strong>${this._reading("odometer", " km")}</strong></div>
            <div><span>平均油耗</span><strong>${this._reading("consumption", " L/100km")}</strong></div>
          </div>
          </div>
        </div>
      </ha-card>`;
    const panel = this.shadowRoot.getElementById("location-panel");
    const toggleLock = () => this._runControl("lock_control", lock === "已解锁" ? "锁车" : "解锁", lock === "已解锁" ? "turn_off" : "turn_on");
    this.shadowRoot.getElementById("lock-control")?.addEventListener("click", toggleLock);
    const lockStatus = this.shadowRoot.getElementById("lock-status");
    if (lockStatus?.classList.contains("status-action")) {
      lockStatus.addEventListener("click", toggleLock);
      lockStatus.addEventListener("keydown", (event) => {
        if (event.key === "Enter" || event.key === " ") { event.preventDefault(); toggleLock(); }
      });
    }
    const windowsStatus = this.shadowRoot.getElementById("windows-status");
    const toggleWindows = () => {
      const closed = this._summary(WINDOWS) === "已关";
      this._runControl("window_control", closed ? "打开全部车窗" : "关闭全部车窗", closed ? "turn_on" : "turn_off");
    };
    if (windowsStatus?.classList.contains("window-action")) {
      windowsStatus.addEventListener("click", toggleWindows);
      windowsStatus.addEventListener("keydown", (event) => {
        if (event.key === "Enter" || event.key === " ") { event.preventDefault(); toggleWindows(); }
      });
    }
    const climatePanel = this.shadowRoot.getElementById("climate-panel");
    const openClimate = () => {
      const target = this._controlEntity("climate_control");
      if (target) this.dispatchEvent(new CustomEvent("hass-more-info", {
        detail: { entityId: target.id }, bubbles: true, composed: true,
      }));
    };
    climatePanel?.addEventListener("click", openClimate);
    climatePanel?.addEventListener("keydown", (event) => {
      if (event.key === "Enter" || event.key === " ") { event.preventDefault(); openClimate(); }
    });
    this.shadowRoot.getElementById("find-car-control")?.addEventListener("click", () => this._runControl("find_car_control", "寻车闪灯", "press"));
    for (const [id, key, label] of [
      ["sunroof-status", "sunroof_close_control", "关闭天窗"],
      ["engine-status", "engine_start_control", "远程启动发动机"],
    ]) {
      const element = this.shadowRoot.getElementById(id);
      if (!element?.classList.contains("status-action")) continue;
      const run = () => this._runControl(key, label, "press");
      element.addEventListener("click", run);
      element.addEventListener("keydown", (event) => {
        if (event.key === "Enter" || event.key === " ") { event.preventDefault(); run(); }
      });
    }
    panel?.addEventListener("click", () => this._openLocationInfo());
    panel?.addEventListener("keydown", (event) => {
      if (event.key === "Enter" || event.key === " ") { event.preventDefault(); this._openLocationInfo(); }
    });
    if (previewUrl && this._hasAmapCredentials()) {
      this._updateLocationAddress(location.latitude, location.longitude);
    }
  }

  _updateLocationAddress(latitude, longitude) {
    const positionKey = `${latitude.toFixed(6)},${longitude.toFixed(6)}`;
    const show = (address) => {
      const attrs = this._state("location")?.attributes || {};
      if (`${Number(attrs.latitude).toFixed(6)},${Number(attrs.longitude).toFixed(6)}` !== positionKey) return;
      const label = this.shadowRoot.getElementById("location-address");
      if (label) { label.textContent = address; label.title = address; }
    };
    if (this._addressCache?.key === positionKey) { show(this._addressCache.address); return; }
    if (this._addressLookup?.key === positionKey) { this._addressLookup.promise.then(show); return; }
    const { key, securityCode } = this._amapCredentials();
    const promise = loadAmap(key, securityCode).then((AMap) => new Promise((resolve) => {
      const [mapLat, mapLon] = amapPosition(latitude, longitude);
      const geocoder = new AMap.Geocoder({ radius: 1000 });
      geocoder.getAddress([mapLon, mapLat], (status, result) => {
        if (status !== "complete" || result?.info !== "OK") { resolve("位置街道暂不可用"); return; }
        const place = result.regeocode || {};
        const street = place.addressComponent?.streetNumber?.street;
        const number = place.addressComponent?.streetNumber?.number;
        const address = street ? `${street}${number || ""}` : place.formattedAddress;
        resolve(address || "位置街道暂不可用");
      });
    })).catch(() => "位置街道暂不可用");
    this._addressLookup = { key: positionKey, promise };
    promise.then((address) => { this._addressCache = { key: positionKey, address }; show(address); });
  }

  _openLocationInfo() {
    if (this._locationDialog?.open) return;
    const entityId = this._find("location");
    this._locationDialog?.remove();
    const dialog = document.createElement("dialog");
    dialog.setAttribute("aria-label", "车辆地图");
    dialog.style.cssText = "width:min(900px,calc(100vw - 32px));max-height:calc(100vh - 32px);padding:0;border:0;border-radius:16px;box-shadow:0 24px 80px #0005;overflow:hidden;background:#fff;color:#222";
    const header = document.createElement("div");
    header.style.cssText = "display:flex;align-items:center;justify-content:space-between;padding:14px 18px;font:500 18px -apple-system,BlinkMacSystemFont,'PingFang SC',sans-serif";
    const title = document.createElement("span");
    title.textContent = "车辆位置";
    const close = document.createElement("button");
    close.type = "button";
    close.textContent = "关闭";
    close.style.cssText = "border:0;background:#edf2f5;border-radius:8px;padding:7px 13px;font:inherit;cursor:pointer";
    close.addEventListener("click", () => dialog.close());
    header.append(title, close);
    const mapHost = document.createElement("div");
    mapHost.style.cssText = "position:relative;height:min(65vh,620px);min-height:300px;overflow:hidden;background:#e8eff1;display:flex;align-items:center;justify-content:center";
    mapHost.textContent = "地图正在加载…";
    dialog.append(header, mapHost);
    dialog.addEventListener("click", (event) => { if (event.target === dialog) dialog.close(); });
    dialog.addEventListener("close", () => { dialog.remove(); if (this._locationDialog === dialog) this._locationDialog = null; });
    document.body.append(dialog);
    this._locationDialog = dialog;
    dialog.showModal();
    if (!entityId) {
      mapHost.textContent = "未找到车辆位置实体。请在卡片配置中指定 location 对应的 device_tracker 实体。";
      return;
    }
    const attrs = this._hass.states[entityId]?.attributes || {};
    const latitude = attrs.latitude;
    const longitude = attrs.longitude;
    if (typeof latitude !== "number" || typeof longitude !== "number" ||
        !Number.isFinite(latitude) || !Number.isFinite(longitude)) {
      mapHost.textContent = "车辆位置实体目前没有有效经纬度，请先在 HA 地图中确认车辆定位。";
      return;
    }
    const [mapLat, mapLon] = amapPosition(latitude, longitude);
    const navigation = document.createElement("a");
    const navigationUrl = new URL("https://uri.amap.com/navigation");
    navigationUrl.searchParams.set("to", `${mapLon},${mapLat},车辆位置`);
    navigationUrl.searchParams.set("mode", "car");
    navigationUrl.searchParams.set("src", "arrizo8-ha");
    const isIOS = /iPhone|iPad|iPod/i.test(navigator.userAgent);
    if (isIOS) {
      const appUrl = new URL("iosamap://path");
      appUrl.searchParams.set("sourceApplication", "Arrizo8HA");
      appUrl.searchParams.set("dlat", String(mapLat));
      appUrl.searchParams.set("dlon", String(mapLon));
      appUrl.searchParams.set("dname", "车辆位置");
      appUrl.searchParams.set("dev", "0");
      appUrl.searchParams.set("t", "0");
      navigation.href = appUrl.toString();
    } else {
      navigationUrl.searchParams.set("callnative", /Android|Mobile/i.test(navigator.userAgent) ? "1" : "0");
      navigation.href = navigationUrl.toString();
      navigation.target = "_blank";
      navigation.rel = "noopener noreferrer";
    }
    navigation.textContent = "导航";
    navigation.title = "在高德地图规划前往车辆位置的路线";
    navigation.style.cssText = "margin-left:auto;margin-right:10px;border-radius:8px;padding:7px 13px;background:#e7f5fa;color:#176985;text-decoration:none;font:500 15px -apple-system,BlinkMacSystemFont,'PingFang SC',sans-serif";
    header.insertBefore(navigation, close);
    if (this._hasAmapCredentials()) {
      this._openJsLocationMap(dialog, mapHost, latitude, longitude);
      return;
    }
    this._openEmbeddedLocationMap(mapHost, latitude, longitude);
  }

  _openEmbeddedLocationMap(mapHost, latitude, longitude) {
    let zoom = 16;
    const makeFrame = () => {
      const frame = document.createElement("iframe");
      frame.title = "车辆位置地图";
      frame.referrerPolicy = "strict-origin-when-cross-origin";
      frame.style.cssText = "display:block;width:100%;height:100%;border:0";
      frame.src = amapUrl(latitude, longitude, zoom);
      return frame;
    };
    const controls = document.createElement("div");
    controls.style.cssText = "position:absolute;right:8px;top:10px;z-index:1;display:grid;gap:5px";
    const zoomButton = (label, change) => {
      const button = document.createElement("button");
      button.type = "button";
      button.textContent = label;
      button.setAttribute("aria-label", change > 0 ? "放大地图" : "缩小地图");
      button.style.cssText = "width:36px;height:36px;border:0;border-radius:8px;background:#fff;color:#14202a;box-shadow:0 2px 9px #0003;font:24px/1 sans-serif;cursor:pointer";
      button.addEventListener("click", () => {
        const next = Math.max(3, Math.min(18, zoom + change));
        if (next === zoom) return;
        zoom = next;
        mapHost.querySelector("iframe")?.replaceWith(makeFrame());
      });
      return button;
    };
    controls.append(zoomButton("+", 1), zoomButton("−", -1));
    const returnButton = document.createElement("button");
    returnButton.type = "button";
    returnButton.innerHTML = '<svg viewBox="0 0 24 24" width="23" height="23" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><path d="M4 9V5a1 1 0 0 1 1-1h4M15 4h4a1 1 0 0 1 1 1v4M20 15v4a1 1 0 0 1-1 1h-4M9 20H5a1 1 0 0 1-1-1v-4"/><circle cx="12" cy="12" r="2" fill="currentColor" stroke="none"/></svg>';
    returnButton.setAttribute("aria-label", "返回车辆位置");
    returnButton.title = "返回车辆位置";
    returnButton.style.cssText = "position:absolute;right:8px;top:92px;z-index:1;display:grid;place-items:center;width:36px;height:36px;border:0;border-radius:50%;padding:0;background:#b6ddeb;color:#14202a;box-shadow:0 2px 9px #0002;cursor:pointer";
    returnButton.addEventListener("click", () => {
      zoom = 16;
      const currentFrame = mapHost.querySelector("iframe");
      currentFrame?.replaceWith(makeFrame());
    });
    mapHost.replaceChildren(makeFrame(), controls, returnButton);
  }

  async _openJsLocationMap(dialog, mapHost, latitude, longitude) {
    try {
      const { key, securityCode } = this._amapCredentials();
      const AMap = await loadAmap(key, securityCode);
      if (!dialog.open) return;
      const [mapLat, mapLon] = amapPosition(latitude, longitude);
      const vehicle = [mapLon, mapLat];
      const surface = document.createElement("div");
      surface.style.cssText = "position:absolute;inset:0";
      const controls = document.createElement("div");
      controls.style.cssText = "position:absolute;right:8px;top:10px;z-index:2;display:grid;gap:5px";
      mapHost.replaceChildren(surface, controls);
      let map;
      let viewMode = "2D";
      let satellite = false;
      const mapLayers = (mode) => {
        const layers = satellite
          ? [new AMap.TileLayer.Satellite(), new AMap.TileLayer.RoadNet()]
          : [AMap.createDefaultLayer()];
        if (mode === "3D") layers.push(new AMap.Buildings({ zooms: [17, 20], heightFactor: 2 }));
        return layers;
      };
      const createMap = (mode, center = vehicle, zoom = 16) => {
        map?.destroy();
        surface.replaceChildren();
        map = new AMap.Map(surface, {
          center, zoom: mode === "3D" ? Math.max(17, zoom) : zoom,
          zooms: [3, 18],
          viewMode: mode, pitch: mode === "3D" ? 60 : 0,
          layers: mapLayers(mode), showBuildingBlock: false,
          scrollWheel: true, resizeEnable: true,
        });
        map.add(new AMap.Marker({ position: vehicle, title: "车辆位置" }));
      };
      const mapTypeButton = document.createElement("button");
      mapTypeButton.type = "button";
      mapTypeButton.style.cssText = "position:absolute;right:10px;bottom:10px;z-index:2;display:grid;gap:3px;justify-items:center;border:0;padding:0;background:transparent;color:#fff;text-shadow:0 1px 3px #0009;font:500 12px -apple-system,BlinkMacSystemFont,'PingFang SC',sans-serif;cursor:pointer";
      const mapTypeImage = document.createElement("span");
      mapTypeImage.style.cssText = "display:block;width:58px;height:58px;overflow:hidden;border:2px solid #fff;border-radius:9px;box-shadow:0 2px 9px #0005";
      mapTypeImage.setAttribute("aria-hidden", "true");
      const mapTypeLabel = document.createElement("span");
      mapTypeButton.append(mapTypeImage, mapTypeLabel);
      const updateMapTypeButton = () => {
        const nextType = satellite ? "标准地图" : "卫星地图";
        mapTypeButton.title = `切换到${nextType}`;
        mapTypeButton.setAttribute("aria-label", mapTypeButton.title);
        mapTypeLabel.textContent = nextType;
        mapTypeImage.innerHTML = satellite ? STANDARD_THUMB_SVG : SATELLITE_THUMB_SVG;
      };
      mapTypeButton.addEventListener("click", () => {
        satellite = !satellite;
        map.setLayers(mapLayers(viewMode));
        updateMapTypeButton();
      });
      updateMapTypeButton();
      mapHost.append(mapTypeButton);
      const button = (label, title, action) => {
        const element = document.createElement("button");
        element.type = "button";
        element.textContent = label;
        element.title = title;
        element.setAttribute("aria-label", title);
        element.style.cssText = "min-width:36px;height:36px;border:0;border-radius:8px;padding:0 8px;background:#fff;color:#14202a;box-shadow:0 2px 9px #0003;font:500 16px sans-serif;cursor:pointer";
        element.addEventListener("click", action);
        return element;
      };
      const modeButton = button("3D", "切换到 3D 地图", () => {
        const center = map.getCenter();
        const nextCenter = [center.lng, center.lat];
        const zoom = map.getZoom();
        const nextMode = viewMode === "2D" ? "3D" : "2D";
        try {
          createMap(nextMode, nextCenter, zoom);
          viewMode = nextMode;
          modeButton.textContent = nextMode === "2D" ? "3D" : "2D";
          modeButton.title = `切换到 ${modeButton.textContent} 地图`;
          modeButton.setAttribute("aria-label", modeButton.title);
        } catch (_) {
          createMap("2D", nextCenter, zoom);
          viewMode = "2D";
          modeButton.textContent = "3D";
          modeButton.title = "当前设备无法显示 3D 地图";
        }
      });
      controls.append(
        button("+", "放大地图", () => map.zoomIn()),
        button("−", "缩小地图", () => map.zoomOut()),
        button("⌖", "返回车辆位置", () => map.setZoomAndCenter(16, vehicle)),
        modeButton,
      );
      createMap("2D");
      dialog.addEventListener("close", () => map?.destroy(), { once: true });
    } catch (_) {
      if (!dialog.open) return;
      this._openEmbeddedLocationMap(mapHost, latitude, longitude);
      const note = document.createElement("div");
      note.textContent = "高德 JS 地图不可用，请检查 Key 和安全密钥。当前使用简化地图。";
      note.style.cssText = "position:absolute;left:10px;bottom:10px;z-index:2;padding:7px 10px;border-radius:8px;background:#fff;color:#333;font:12px sans-serif";
      mapHost.append(note);
    }
  }
}

Arrizo8OverviewCard.css = `
  :host { display:block; width:100%; container-type:inline-size; }
  ha-card { display:block; width:100%; margin:0; border:0; border-radius:0; overflow:hidden; background:transparent; box-shadow:none; }
  .canvas { box-sizing:border-box; width:100%; min-height:100%; padding:30px clamp(22px,4vw,64px) 34px; color:#171717; font-family:-apple-system,BlinkMacSystemFont,"PingFang SC","Microsoft YaHei",sans-serif; line-height:1.4; background-image:linear-gradient(180deg,rgba(255,255,255,.06),rgba(255,255,255,.48) 78%,rgba(250,252,255,.72)),var(--sky); background-size:cover; background-position:center top; }
  .left-column,.right-column { min-width:0; }
  .eyebrow { font-size:17px; font-weight:500; letter-spacing:0; color:#222; }
  .eyebrow span { margin-left:6px; font-size:13px; color:#666; font-weight:400; }
  .topline { display:flex; justify-content:space-between; align-items:flex-start; margin-top:20px; gap:16px; }
  .range { font-size:66px; line-height:1.1; letter-spacing:-1.5px; font-weight:400; font-variant-numeric:tabular-nums; }
  .range small { margin-left:4px; font-size:19px; letter-spacing:0; font-weight:400; }
  .lock { margin-top:6px; flex:none; border:0; background:rgba(255,255,255,.65); padding:7px 14px; border-radius:999px; font-size:14px; font-weight:400; cursor:pointer; }
  .lock:disabled { cursor:default; opacity:1; }
  .lock.unlocked { color:#b34149; }
  .fuelrow { margin-top:16px; display:flex; gap:14px; align-items:center; font-size:17px; }
  .fuelbar { width:116px; height:7px; background:rgba(49,75,111,.13); border-radius:99px; overflow:hidden; }
  .fuelbar i { display:block; height:100%; background:#5bb9dc; border-radius:inherit; }
  .vehicle { display:grid; grid-template-columns:minmax(0,.9fr) minmax(0,2.2fr) minmax(0,.9fr); align-items:stretch; gap:2px; margin:28px 0 0; }
  .car-frame { position:relative; width:100%; aspect-ratio:1200/1520; overflow:hidden; filter:drop-shadow(0 12px 10px rgba(23,36,55,.18)); }
  .car { display:block; width:100%; height:auto; }
  .tyres { display:flex; flex-direction:column; justify-content:space-around; padding:19% 6px 14%; position:relative; z-index:1; }
  .tyres.right { text-align:right; }
  .tyre-val strong { display:block; font-size:clamp(20px,2vw,28px); line-height:1.12; font-weight:400; white-space:nowrap; font-variant-numeric:tabular-nums; letter-spacing:-.4px; }
  .tyre-val strong span { display:inline-block; margin-left:5px; font-size:.58em; font-weight:400; letter-spacing:0; vertical-align:baseline; }
  .roof-layer { position:absolute; inset:0; display:block; width:100%; height:auto; pointer-events:none; z-index:2; }
  .window-layer { position:absolute; display:block; height:auto; pointer-events:none; z-index:3; }
  .window-layer { opacity:.8; }
  .hood-layer { position:absolute; top:2%; left:28%; width:44%; height:auto; opacity:.7; z-index:3; pointer-events:none; }
  .tire-mark { position:absolute; z-index:4; width:14%; height:17%; border-radius:10px; background:rgba(52,178,228,.43); box-shadow:0 0 9px rgba(42,170,216,.1); }
  .tire-mark.fl { top:26%; left:20%; }.tire-mark.fr { top:26%; right:20%; }
  .tire-mark.bl { top:67%; left:20%; }.tire-mark.br { top:67%; right:20%; }
  .image-note { margin:0 0 7px; text-align:center; color:#9a4c42; font-size:11px; }
  .info-pair { display:grid; grid-template-columns:1fr 1fr; gap:14px; margin-top:2px; }
  .glass-panel { background:rgba(255,255,255,.74); border-radius:16px; }
  .info-pair .glass-panel { min-height:132px; padding:18px 20px; box-sizing:border-box; overflow:hidden; }
  .panel-label { font-size:17px; font-weight:500; display:flex; gap:8px; align-items:center; }
  .icon { font-size:21px; line-height:1; color:#4b7597; }
  .panel-main { font-size:22px; margin-top:14px; font-weight:400; }
  .panel-main span { font-size:17px; }
  .panel-sub { margin-top:6px; font-size:12px; color:#777; }
  .climate-action { cursor:pointer; }
  .climate-action:hover { background:rgba(255,255,255,.91); }
  .climate-action:focus-visible { outline:2px solid #3ba9d5; }
  .lock:not(:disabled):hover { background:#e7f5fa; }
  .location { position:relative; cursor:pointer; padding:0 !important; }
  .location:focus-visible { outline:2px solid #3ba9d5; }
   .map-host { position:absolute; inset:0; background-color:#f5f6f5; background-position:center; background-size:cover; pointer-events:none; }
   .map-preview-frame { display:block; width:100%; height:100%; border:0; pointer-events:none; }
   .location-address { position:absolute;z-index:1;top:0;left:0;right:0;height:61px;box-sizing:border-box;padding:10px 58px 8px 13px;border-radius:14px 14px 0 0;background:rgba(255,255,255,.94);box-shadow:0 2px 10px #0001;color:#242424;pointer-events:none; }
   .location-address span,.location-address strong { display:block;overflow:hidden;text-overflow:ellipsis;white-space:nowrap; }
   .location-address span { font-size:12px;font-weight:600;line-height:1.2; }
   .location-address strong { margin-top:5px;font-size:12px;font-weight:400;line-height:1.3; }
  .map-nav { position:absolute; z-index:1; top:13px; right:13px; width:40px; height:40px; border-radius:50%; display:grid; place-items:center; color:#222; background:rgba(255,255,255,.88); box-shadow:0 2px 12px #0001; pointer-events:none; }
  .map-nav svg { width:24px; height:24px; }
  .timestamps { display:flex; justify-content:center; gap:14px; flex-wrap:wrap; margin:23px 0; font-size:12px; color:#777; }
  .timestamps div { display:flex; gap:5px; }.timestamps strong { color:#555; font-weight:400; }
  .status-panel { padding:20px 18px 22px; }
  .status-heading { display:flex; align-items:center; justify-content:space-between; gap:10px; margin:0 2px 15px; }
  .section-heading { font-size:19px; font-weight:500; margin:0; }
  .find-car-action { border:0; border-radius:999px; padding:6px 11px; background:rgba(94,176,210,.13); color:#226a88; font-size:12px; font-weight:500; font-family:inherit; cursor:pointer; }
  .find-car-action:hover { background:rgba(94,176,210,.25); }
  .status-grid { display:grid; grid-template-columns:repeat(7,minmax(0,1fr)); }
  .status-grid > * { text-align:center; border-right:1px solid rgba(102,123,150,.18); }
  .status-grid > *:last-child { border-right:none; }
  .status-grid .window-action,.status-grid .status-action { cursor:pointer; border-radius:8px; }
  .status-grid .window-action:hover,.status-grid .status-action:hover { background:rgba(108,190,220,.17); }
  .status-grid .window-action:focus-visible,.status-grid .status-action:focus-visible { outline:2px solid #3ba9d5; }
  .status-grid .window-action strong,.status-grid .status-action strong { color:#226a88; }
  .status-grid span,.status-grid strong { display:block; }
  .status-grid span { font-size:15px; color:#252525; }
  .status-grid strong { font-size:14px; font-weight:400; color:#777; margin-top:11px; min-height:20px; }
  .metrics { padding:4px 22px; margin-top:14px; }
  .metrics > div { display:flex; align-items:center; justify-content:space-between; padding:20px 2px; font-size:16px; }
  .metrics > div + div { border-top:1px solid rgba(91,113,136,.14); }
  .metrics strong { font-size:17px; font-weight:400; font-variant-numeric:tabular-nums; }
  @container (min-width: 1050px) {
    .canvas { display:grid; grid-template-columns:minmax(0,1.2fr) minmax(450px,.8fr); align-items:center; gap:clamp(36px,4vw,76px); min-height:calc(100dvh - 88px); padding-top:20px; padding-bottom:20px; }
    .left-column { width:100%; max-width:850px; margin:auto; }
    .right-column { width:100%; max-width:690px; margin:auto; }
    .vehicle { max-width:min(680px,75dvh); margin:8px auto 0; }
    .tyres.left { text-align:right; padding-right:17px; }
    .tyres.right { text-align:left; padding-left:17px; }
    .info-pair { grid-template-columns:1fr 1fr; }
    .info-pair .glass-panel { min-height:180px; }
    .timestamps { justify-content:flex-start; margin:17px 0; }
  }
  @media(max-width:480px) {
    .canvas { padding:17px 18px 18px; }
    .eyebrow { font-size:15px; }
    .topline { margin-top:12px; }
    .range { font-size:54px; }
    .fuelrow { margin-top:8px; }
    .vehicle { margin:12px 0 0; grid-template-columns:minmax(0,1fr) minmax(0,2.2fr) minmax(0,1fr); }
    .tyres { padding-left:2px; padding-right:2px; }
    .tyre-val strong { font-size:24px; }.tyre-val strong span { font-size:13px; margin-left:3px; }
    .info-pair { gap:9px; }.info-pair .glass-panel { padding:10px; min-height:150px; }
    .panel-label { font-size:13px; }.panel-main { font-size:18px; }
    .map-nav { width:34px; height:34px; top:9px; right:9px; }
    .map-nav svg { width:21px; height:21px; }
    .status-panel { padding:12px 10px 13px; }.status-grid span,.status-grid strong { font-size:12px; }
    .status-heading { margin-bottom:10px; }.section-heading { font-size:16px; }
    .status-grid { grid-template-columns:repeat(4,minmax(0,1fr)); row-gap:12px; }
    .status-grid > *:nth-child(4) { border-right:none; }
    .metrics { margin-top:8px; }.metrics > div { padding:12px 2px; }
    .timestamps { gap:3px; flex-direction:column; align-items:center; margin:10px 0; }
  }
  @media(max-width:350px) {
    .tyre-val strong { font-size:16px; }.tyre-val strong span { font-size:10px; }
    .vehicle { grid-template-columns:minmax(0,1fr) minmax(0,2fr) minmax(0,1fr); }
    .status-grid span,.status-grid strong { font-size:10px; }
  }
  @media(max-width:480px) and (max-height:850px) {
    .canvas { padding-top:8px; padding-bottom:8px; }
    .vehicle { max-width:295px; margin:5px auto 0; }
    .info-pair .glass-panel { min-height:125px; padding:8px 10px; }
    .panel-main { margin-top:8px; }
    .status-panel { padding-top:9px; padding-bottom:10px; }
    .metrics > div { padding:7px 2px; }
    .timestamps { margin:7px 0; }
  }
  @media(max-width:480px) and (max-height:750px) {
    .canvas { padding-top:5px; padding-bottom:5px; }
    .eyebrow { font-size:13px; }.topline { margin-top:6px; }
    .range { font-size:46px; }.fuelrow { margin-top:3px; font-size:14px; }
    .vehicle { max-width:270px; margin:3px auto 0; }
    .tyre-val strong { font-size:17px; }
    .info-pair .glass-panel { min-height:108px; }
    .panel-sub { font-size:10px; margin-top:2px; }
    .status-panel { padding-top:7px; padding-bottom:8px; }
    .status-heading { margin-bottom:6px; }
    .metrics > div { padding:6px 2px; }
  }
`;

customElements.define("arrizo8-overview-card", Arrizo8OverviewCard);
window.customCards = window.customCards || [];
window.customCards.push({
  type: "arrizo8-overview-card",
  name: "艾瑞泽8俯视车况",
  description: "白色艾瑞泽8的动态俯视车况卡片",
});
