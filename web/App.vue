<script setup>
import { ref, computed, onMounted, watch, nextTick } from "vue";
import {
  AudioLines,
  ChevronLeft,
  ChevronRight,
  Plus,
  ListChecks,
  Search,
  History,
  Filter,
  Download,
  X,
  Check,
  FileText,
  Sparkles,
  ScanText,
  ArrowUpRight,
  CircleAlert,
  Headphones,
  ChevronDown,
} from "lucide-vue-next";
import Player from "./Player.vue";
const levels = { high: "高意向", medium: "中意向", low: "低意向" };
const fields = {
  company_name: "企业抬头",
  intent_level: "意向等级",
  intent_reason: "判断依据",
  demand_summary: "客户需求",
  next_action: "跟进建议",
  industry: "行业",
  area: "地区",
  contact_name: "联系人",
  contact_title: "职位",
  phone: "手机号",
  mendian: "门店数",
  shejishi: "设计师人数",
  call_time: "通话时间",
};
const list = ref([]),
  item = ref(),
  draft = ref({}),
  history = ref([]),
  selected = ref([]),
  q = ref(""),
  status = ref("pending"),
  filter = ref(""),
  busy = ref(false),
  modal = ref(""),
  tab = ref("text"),
  flash = ref(""),
  error = ref(""),
  alias = ref(""),
  note = ref(""),
  learn = ref(false),
  batch = ref({}),
  txt = ref(""),
  llm = ref(false),
  files = ref([]),
  progress = ref(""),
  player = ref(),
  highlight = ref(),
  filterOpen = ref(false),
  bulk = ref(false),
  mobile = ref("list");
let ticket = 0,
  timer;
const pending = computed(() =>
  list.value.filter((x) => x.lead.need_human_review),
);
const shown = computed(() =>
  list.value.filter(
    (x) =>
      (status.value === "all" ||
        x.lead.need_human_review === (status.value === "pending")) &&
      (!filter.value || (x.lead.intent_level || "unknown") === filter.value) &&
      (number(x) + JSON.stringify(x))
        .toLowerCase()
        .includes(q.value.trim().toLowerCase()),
  ),
);
const pos = computed(() =>
  shown.value.findIndex((x) => x.id === item.value?.id),
);
const label = (x) =>
  x.lead.company_name ||
  x.title ||
  x.company?.mentions?.[0] ||
  x.mentions?.[0] ||
  x.lead.industry ||
  "新线索";
const number = (x) =>
  x.sample != null
    ? "#" + String(x.sample).padStart(2, "0")
    : "#" + x.id.slice(0, 5);
const time = (s) =>
  [Math.floor(s / 60), Math.floor(s % 60)]
    .map((n) => String(n).padStart(2, "0"))
    .join(":");
const quotes = computed(() =>
  [
    ...(item.value?.intent.quotes || []),
    ...(item.value?.evidence || []),
  ].filter(
    (h, i, a) =>
      a.findIndex((b) => b.turn === h.turn && b.quote === h.quote) === i,
  ),
);
const changed = computed(() =>
  Object.keys(fields).filter(
    (k) => (draft.value[k] || null) !== (item.value?.lead[k] || null),
  ),
);
const dirty = computed(() => changed.value.length || learn.value);
function toast(s) {
  flash.value = s;
  clearTimeout(timer);
  timer = setTimeout(() => (flash.value = ""), 3600);
}
async function api(path, data) {
  const res = await fetch(
    path,
    data
      ? {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(data),
        }
      : { cache: "no-store" },
  );
  const obj = await res.json();
  if (!res.ok)
    throw Error(
      typeof obj.detail === "string" ? obj.detail : "请检查输入内容和字段长度",
    );
  return obj;
}
async function refresh() {
  let a = [],
    part;
  do {
    part = await api("/leads?limit=100&offset=" + a.length);
    a.push(...part);
  } while (part.length === 100);
  list.value = a;
}
function ok() {
  return !dirty.value || confirm("放弃未保存的修正？");
}
async function pick(row, force = false) {
  if (!force && (!ok() || busy.value)) return;
  const n = ++ticket;
  if (!row) {
    item.value = null;
    draft.value = {};
    learn.value = false;
    mobile.value = "list";
    return;
  }
  try {
    const path = "/leads/" + row.id;
    const [d, h] = await Promise.all([api(path), api(path + "/history")]);
    if (ticket !== n) return;
    item.value = d;
    draft.value = { ...d.lead };
    history.value = h.reverse();
    learn.value = false;
    alias.value = "";
    note.value = "";
    tab.value = "text";
    highlight.value = null;
    if (!force) mobile.value = "text";
    await nextTick();
    document
      .querySelectorAll(".scroll.reset")
      .forEach((el) => (el.scrollTop = 0));
    document
      .getElementById("row" + row.id)
      ?.scrollIntoView({ block: "nearest" });
  } catch (e) {
    toast(e.message);
  }
}
window.addEventListener("beforeunload", (e) => {
  if (dirty.value) {
    e.preventDefault();
    e.returnValue = "";
  }
});
onMounted(async () => {
  try {
    await refresh();
    await pick(shown.value[0], true);
  } catch (e) {
    toast(e.message);
  }
});
watch([status, q, filter], () => {
  selected.value = [];
  if (!dirty.value && pos.value < 0) pick(shown.value[0], true);
});
function move(by) {
  pick(shown.value[pos.value + by]);
}
async function jump(h) {
  tab.value = "text";
  mobile.value = "text";
  highlight.value = h;
  await nextTick();
  document
    .getElementById("turn" + h.turn)
    ?.scrollIntoView({ block: "center", behavior: "smooth" });
  if (h.segment_start_sec != null) player.value?.seek(h.segment_start_sec);
}
function parts(t) {
  const h =
    highlight.value?.turn === t.id
      ? highlight.value
      : quotes.value.find((x) => x.turn === t.id);
  if (!h) return [t.text];
  return [
    t.text.slice(0, h.char_start),
    t.text.slice(h.char_start, h.char_end),
    t.text.slice(h.char_end),
  ];
}
function dialog(name) {
  error.value = "";
  modal.value = name;
  batch.value = {};
  note.value = "";
  files.value = [];
  txt.value = "";
  llm.value = false;
}
async function archive(reason) {
  busy.value = true;
  try {
    const next = nextRow();
    await api("/leads/" + item.value.id + "/archive", {
      reason,
      version: item.value.version,
      changes: {},
    });
    modal.value = "";
    learn.value = false;
    selected.value = [];
    await refresh();
    await pick(next || shown.value[0], true);
    mobile.value = "list";
    toast("已归档 · " + reason);
  } catch (e) {
    error.value = e.message;
  } finally {
    busy.value = false;
  }
}
function close() {
  if (!busy.value) modal.value = "";
}
const target = computed(() =>
  shown.value.filter((r) => selected.value.includes(r.id)),
);
const nextRow = () => shown.value[pos.value + 1] || shown.value[pos.value - 1];
async function save(many) {
  if (busy.value) return;
  error.value = "";
  const d = item.value;
  try {
    let changes = many
      ? Object.fromEntries(
          Object.entries(batch.value).filter(([, v]) => v?.trim()),
        )
      : Object.fromEntries(
          changed.value.map((k) => [k, draft.value[k]?.trim() || null]),
        );
    if (many && !target.value.length) throw Error("请先选择线索");
    if (!many && !draft.value.intent_level) throw Error("请先补充意向等级");
    if (changes.intent_level && !changes.intent_reason)
      throw Error("修改意向时请补充新的判断依据");
    if (
      many &&
      !changes.intent_level &&
      target.value.some((x) => !x.lead.intent_level)
    )
      throw Error("包含待判记录，请补充意向等级和依据");
    if (
      !many &&
      learn.value &&
      (!alias.value.trim() || !draft.value.company_name || !draft.value.area)
    )
      throw Error("请填写已核实的企业全称、地区和别名");
    if (many && dirty.value) throw Error("请先保存或取消当前单条修正");
    const review = {
      version: d.version,
      changes,
      reason: note.value.trim() || "核对原文后确认",
      verified_alias: !many && learn.value ? alias.value.trim() : null,
    };
    const n = many ? target.value.length : 1;
    const next = many
      ? shown.value.find((x) => !selected.value.includes(x.id))
      : nextRow();
    busy.value = true;
    if (many)
      await api("/reviews/batch", {
        versions: Object.fromEntries(
          target.value.map((x) => [x.id, x.version]),
        ),
        review,
      });
    else await api("/leads/" + d.id + "/review", review);
    modal.value = "";
    selected.value = [];
    bulk.value = false;
    learn.value = false;
    await refresh();
    await pick(
      shown.value.find((x) => x.id === next?.id) || shown.value[0],
      true,
    );
    mobile.value = "list";
    toast("已确认 " + n + " 条线索，可在已审核中查看");
  } catch (e) {
    error.value = e.message;
  } finally {
    busy.value = false;
  }
}
async function add() {
  if (!ok()) return;
  busy.value = true;
  error.value = "";
  let created = [];
  try {
    let all = [...files.value];
    if (txt.value.trim()) all.unshift({ text: async () => txt.value });
    if (!all.length) throw Error("请先粘贴文本或选择 TXT 文件");
    for (const [i, f] of all.entries()) {
      progress.value = "分析中 " + (i + 1) + " / " + all.length;
      const d = await api("/analyze", {
        text: await f.text(),
        use_llm: llm.value,
      });
      created.push(d);
    }
    modal.value = "";
    toast(
      "已导入 " +
        created.length +
        " 条" +
        (llm.value && created.some((x) => x.mode === "rules")
          ? "，有记录已降级为规则分析"
          : ""),
    );
  } catch (e) {
    files.value = [];
    txt.value = "";
    error.value =
      "已完成 " + created.length + " 条，剩余请重新提交。" + e.message;
  } finally {
    busy.value = false;
    if (created.length) {
      status.value = "all";
      q.value = "";
      filter.value = "";
      await refresh();
      await pick(created[0], true);
      mobile.value = "text";
    }
  }
}
async function download() {
  try {
    const content = await api("/leads/" + item.value.id + "/sql");
    const a = document.createElement("a");
    a.href = URL.createObjectURL(
      new Blob([JSON.stringify(content, null, 2)], {
        type: "application/json",
      }),
    );
    a.download = item.value.id + ".json";
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 5000);
  } catch (e) {
    toast(e.message);
  }
}
function selectAll() {
  selected.value =
    selected.value.length === shown.value.length
      ? []
      : shown.value.map((x) => x.id);
}
</script>
<template>
  <header>
    <div class="logo"><AudioLines :size="24" /></div>
    <strong>SDR Desk</strong><span class="divider"></span><b>线索审核</b
    ><span class="grow"></span><span class="local"><i></i>本地工作区</span
    ><button class="primary" @click="dialog('import')"><Plus />导入通话</button>
  </header>
  <nav class="mobile">
    <button
      v-for="(v, k) in { list: '审核队列', text: '通话记录', form: '线索详情' }"
      :class="{ chosen: mobile === k }"
      @click="mobile = k"
    >
      {{ v }}
    </button>
  </nav>
  <main :class="'show-' + mobile">
    <aside class="panel left">
      <div class="pad">
        <div class="line">
          <h2>审核队列</h2>
          <span class="grow"></span
          ><button
            class="plain"
            v-if="status === 'pending'"
            @click="
              bulk = !bulk;
              selected = [];
            "
          >
            <ListChecks />{{ bulk ? "退出批量" : "批量审核" }}
          </button>
        </div>
        <div class="tabs">
          <button
            v-for="(v, k) in { pending: '待审核', done: '已审核', all: '全部' }"
            :class="{ chosen: status === k }"
            @click="
              status = k;
              bulk = false;
            "
          >
            {{ v }}
            <small>{{
              k === "all"
                ? list.length
                : k === "pending"
                  ? pending.length
                  : list.length - pending.length
            }}</small>
          </button>
        </div>
        <div class="line">
          <div class="search">
            <Search /><input
              v-model="q"
              placeholder="搜索企业、需求或编号"
              aria-label="搜索线索"
            />
          </div>
          <button
            class="icon"
            aria-label="筛选意向"
            :class="{ chosen: filter }"
            @click="filterOpen = !filterOpen"
          >
            <Filter />
          </button>
        </div>
        <select
          v-if="filterOpen || filter"
          v-model="filter"
          aria-label="意向筛选"
        >
          <option value="">全部意向</option>
          <option v-for="(v, k) in { ...levels, unknown: '待判定' }" :value="k">
            {{ v }}
          </option>
        </select>
        <div v-if="bulk" class="line bulk">
          <label
            ><input
              type="checkbox"
              :checked="selected.length === shown.length && !!shown.length"
              @change="selectAll"
            />
            全选</label
          ><span class="grow"></span
          ><button
            class="primary"
            :disabled="!selected.length || selected.length > 100"
            @click="dialog('batch')"
          >
            批量处理 ({{ selected.length }})
          </button>
        </div>
      </div>
      <div class="scroll queue">
        <div
          v-for="r in shown"
          :key="r.id"
          :id="'row' + r.id"
          class="row"
          :class="{ active: item?.id === r.id }"
        >
          <input
            v-if="bulk"
            type="checkbox"
            :aria-label="'选择' + number(r)"
            v-model="selected"
            :value="r.id"
          />
          <button class="rowbody" @click="pick(r)">
            <span class="line"
              ><b>{{ label(r) }}</b
              ><span :class="['tag', r.lead.intent_level]">{{
                r.disposition ||
                levels[r.lead.intent_level] ||
                (r.routes.includes("售后") ? "售后" : "待判定")
              }}</span></span
            >
            <span class="snippet">{{
              r.lead.demand_summary || r.lead.intent_reason
            }}</span>
            <span class="meta"
              >{{ number(r) }}　·　{{ r.lead.industry || "行业待核实" }}　·　{{
                r.lead.need_human_review ? "待审核" : "已审核"
              }}</span
            >
          </button>
        </div>
        <p class="empty" v-if="!shown.length">暂无匹配线索</p>
      </div>
    </aside>
    <template v-if="item">
      <section class="panel center">
        <div class="pad">
          <div class="line">
            <span class="serial">{{ number(item) }}</span>
            <h2>{{ label(item) }}</h2>
            <span class="grow"></span>
            <button
              class="icon"
              aria-label="上一条"
              @click="move(-1)"
              :disabled="pos <= 0"
            >
              <ChevronLeft /></button
            ><button
              class="icon"
              aria-label="下一条"
              @click="move(1)"
              :disabled="pos < 0 || pos === shown.length - 1"
            >
              <ChevronRight />
            </button>
          </div>
          <div class="muted sub">
            {{
              item.sample != null
                ? "脱敏转写 · 原始录音仅供本地回听"
                : item.lead.call_time || "文本导入"
            }}　·　{{ item.mode === "llm" ? "大模型分析" : "规则初筛" }}
          </div>
          <Player
            ref="player"
            v-if="item.sample != null"
            :key="item.id"
            :src="'/leads/' + item.id + '/audio'"
          />
          <div class="switch">
            <button :class="{ on: tab === 'text' }" @click="tab = 'text'">
              <FileText />通话原文</button
            ><button :class="{ on: tab === 'proof' }" @click="tab = 'proof'">
              <ScanText />提取证据 {{ quotes.length }}</button
            ><button :class="{ on: tab === 'agent' }" @click="tab = 'agent'">
              <Sparkles />分析过程
            </button>
          </div>
        </div>
        <div class="scroll reset transcript" v-if="tab === 'text'">
          <article
            v-for="t in item.turns"
            :key="t.id"
            :id="'turn' + t.id"
            :class="{ focus: highlight?.turn === t.id }"
          >
            <button
              class="stamp"
              @click="t.second != null && player?.seek(t.second)"
            >
              {{ t.second != null ? time(t.second) : "U" + t.id }}
            </button>
            <div>
              <b v-if="t.role !== '未知'">{{ t.role }}　</b
              ><template v-for="(s, i) in parts(t)"
                ><mark v-if="i === 1">{{ s }}</mark
                ><template v-else>{{ s }}</template></template
              >
            </div>
          </article>
        </div>
        <div class="scroll reset info" v-else-if="tab === 'proof'">
          <button class="proof" v-for="h in quotes" @click="jump(h)">
            <span class="line"
              >{{
                fields[h.field] ||
                {
                  company: "企业提及",
                  excluded: "否认主体",
                  route: "业务分流",
                }[h.field] ||
                "意向依据"
              }}
              ·
              {{
                h.segment_start_sec != null
                  ? time(h.segment_start_sec)
                  : "U" + h.turn
              }}<ArrowUpRight /></span
            >{{ h.quote }}
          </button>
          <p v-if="!quotes.length">暂无可定位引文，请回听确认。</p>
        </div>
        <div class="scroll reset info" v-else>
          <h3>企业识别</h3>
          <p>原文提及　{{ item.company.mentions.join("、") || "无" }}</p>
          <p>已排除　{{ item.company.excluded.join("、") || "无" }}</p>
          <p v-for="s in item.company.trace">
            {{ s.tool || s.action }} ·
            {{ s.reason || s.query || "本地企业库" }}
            {{ s.hits != null ? "匹配 " + s.hits + " 条" : "" }}
          </p>
          <h3>模型原始判断</h3>
          <p>{{ item.intent.model_reason || item.intent.reason }}</p>
          <h3>审核触发原因</h3>
          <p v-for="s in item.review_reasons">{{ s }}</p>
        </div>
      </section>
      <section class="panel right">
        <div class="line top">
          <h2>线索详情</h2>
          <span class="grow"></span
          ><button class="plain" @click="dialog('history')">
            <History />修改记录
          </button>
        </div>
        <div class="scroll reset fields">
          <div class="risk" v-if="item.lead.need_human_review">
            <div class="line">
              <CircleAlert /><b>需要人工审核</b><span class="grow"></span>置信度
              {{ Math.round(item.lead.confidence_score * 100) }}%
            </div>
            <button
              @click="
                tab = 'agent';
                mobile = 'text';
              "
            >
              {{
                item.review_reasons.find((x) => x.includes("企业")) ||
                item.review_reasons[0]
              }}
              · 查看全部 {{ item.review_reasons.length }} 项 <ArrowUpRight />
            </button>
          </div>
          <div class="approved" v-else>
            {{ item.disposition || "已审核通过" }} · 版本 {{ item.version }}
          </div>
          <label
            >企业抬头<input
              v-model="draft.company_name"
              placeholder="待核实，输入企业全称"
          /></label>
          <button
            class="candidate"
            v-for="c in item.company.candidates"
            @click="draft.company_name = c.name"
          >
            {{ c.name }} · {{ c.local ? "本地" : "搜索" }}
            {{ Math.round(c.score * 100) }}%
          </button>
          <label class="small"
            ><input type="checkbox" v-model="learn" />
            将核实过的别名加入企业库</label
          >
          <input v-if="learn" v-model="alias" placeholder="输入已核验的别名" />
          <h3>客户意向</h3>
          <div class="levels">
            <button
              v-for="(v, k) in levels"
              :class="[k, { on: draft.intent_level === k }]"
              @click="draft.intent_level = k"
            >
              <i />{{ v }}
            </button>
          </div>
          <div class="line">
            <h3>判断依据</h3>
            <span class="grow"></span
            ><button
              v-if="item.intent.quotes?.length"
              class="plain purple"
              @click="jump(item.intent.quotes[0])"
            >
              <ScanText />定位原文
            </button>
          </div>
          <textarea
            rows="3"
            aria-label="判断依据"
            v-model="draft.intent_reason"
          />
          <label
            >客户需求<textarea rows="3" v-model="draft.demand_summary" />
          </label>
          <label
            >下一步建议<textarea rows="2" v-model="draft.next_action" />
          </label>
          <details>
            <summary>更多客户信息 <ChevronDown /></summary>
            <div class="grid">
              <label v-for="k in Object.keys(fields).slice(5)"
                >{{ fields[k] }}<input v-model="draft[k]" placeholder="未提供"
              /></label>
            </div>
          </details>
        </div>
        <footer>
          <button
            v-if="item.lead.need_human_review"
            class="plain"
            @click="dialog('archive')"
          >
            非商机</button
          ><button
            v-if="!item.lead.need_human_review && !item.disposition"
            @click="download"
          >
            <Download />导出 JSON</button
          ><button
            v-else-if="item.lead.need_human_review"
            @click="dialog('defer')"
          >
            暂缓</button
          ><button class="primary grow" @click="dialog('review')">
            <Check />{{ changed.length || learn ? "修正并通过" : "确认通过" }}
          </button>
        </footer>
      </section>
    </template>
    <section v-else class="panel welcome">
      <Headphones :size="40" />
      <h2>选择线索开始审核</h2>
      <button @click="dialog('import')">导入通话</button>
    </section>
  </main>
  <div v-if="modal" class="veil" @click.self="close" @keydown.esc="close">
    <div class="dialog" role="dialog" aria-modal="true">
      <div class="line">
        <h2>
          {{
            {
              import: "导入通话",
              batch: "批量修正并通过",
              review: "确认审核结果",
              history: "修改记录",
              archive: "归档为非商机",
              defer: "暂不处理",
            }[modal]
          }}
        </h2>
        <span class="grow"></span
        ><button aria-label="关闭" class="icon" @click="close"><X /></button>
      </div>
      <template v-if="modal === 'import'">
        <label
          >通话转写文本<textarea
            v-model="txt"
            rows="7"
            placeholder="销售：您好，请问有什么需要？&#10;客户：我们想了解企业版的报价。"
          />
        </label>
        <label
          >或批量导入 TXT，每份文件一通电话<input
            type="file"
            accept=".txt"
            multiple
            @change="files = Array.from($event.target.files)"
        /></label>
        <label class="small"
          ><input type="checkbox" v-model="llm" />
          调用已配置的大模型（请先脱敏）</label
        >
        <p class="muted">
          {{
            llm
              ? "完整输入将发送给当前配置的模型服务。"
              : "仅用本地规则初筛，不发送到模型。"
          }}
        </p>
        <button class="primary" :disabled="busy" @click="add">
          {{ busy ? progress : "开始分析" }}
        </button></template
      >
      <template v-else-if="modal === 'history'"
        ><p v-if="!history.length">暂无人工修改</p>
        <div class="record" v-for="r in history">
          <b>V{{ r.version }} → V{{ r.version + 1 }} · {{ r.created }} UTC</b>
          <p>{{ r.reason }}</p>
          <p
            v-for="k in Object.keys(fields).filter(
              (k) => r.before[k] !== r.after[k],
            )"
          >
            {{ fields[k] }}　{{ r.before[k] || "空" }} →
            {{ r.after[k] || "空" }}
          </p>
        </div></template
      >
      <template v-else-if="modal === 'archive'"
        ><p>
          请选择归档原因。此通话将移至已审核，不进入 CRM。未保存的编辑将丢弃。
        </p>
        <div class="line">
          <button :disabled="busy" @click="archive('售后分流')">售后分流</button
          ><button :disabled="busy" @click="archive('无效通话')">
            无效通话
          </button>
        </div></template
      >
      <template v-else-if="modal === 'defer'"
        ><p>保留待审核状态，放弃当前未保存的编辑。</p>
        <button
          class="primary"
          @click="
            close();
            pick(nextRow() || item, true);
          "
        >
          继续审核
        </button></template
      >
      <template v-else>
        <template v-if="modal === 'batch'"
          ><p>
            将通过 {{ target.length }} 条，留空字段保留各自原值。{{
              target.map((x) => number(x)).join(" ")
            }}
          </p>
          <label
            >统一企业抬头<input
              v-model="batch.company_name"
              placeholder="仅适用于同一主体"
          /></label>
          <label
            >统一意向<select v-model="batch.intent_level">
              <option value="">保留原等级</option>
              <option v-for="(v, k) in levels" :value="k">{{ v }}</option>
            </select></label
          >
          <label
            >统一判断依据<textarea
              v-model="batch.intent_reason"
              rows="2"
            /></label
        ></template>
        <template v-else
          ><p>
            {{ label(item) }} · {{ levels[draft.intent_level] || "意向待判" }}
          </p>
          <p v-for="k in changed">
            {{ fields[k] }}　{{ item.lead[k] || "空" }} → {{ draft[k] || "空" }}
          </p>
          <p v-if="!draft.company_name" class="warn">
            企业抬头为空，确认后将保留空值。
          </p></template
        >
        <label
          >审核备注<input v-model="note" placeholder="核对原文后确认"
        /></label>
        <button
          class="primary"
          :disabled="busy"
          @click="save(modal === 'batch')"
        >
          {{ busy ? "保存中…" : "确认并保存" }}
        </button>
      </template>
      <p class="warn" role="alert" v-if="error">{{ error }}</p>
    </div>
  </div>
  <div class="toast" role="status" v-if="flash">{{ flash }}</div>
</template>
