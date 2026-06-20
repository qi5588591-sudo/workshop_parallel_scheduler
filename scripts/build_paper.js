const fs = require("fs");
const path = require("path");

const {
  AlignmentType,
  BorderStyle,
  Document,
  HeadingLevel,
  ImageRun,
  Packer,
  PageBreak,
  Paragraph,
  Table,
  TableCell,
  TableRow,
  TextRun,
  WidthType,
} = require("docx");

const ROOT = path.resolve(__dirname, "..");
const OUT_DIR = path.join(ROOT, "docs");
const FIG_DIR = path.join(ROOT, "docs", "figures");

fs.mkdirSync(FIG_DIR, { recursive: true });

function readCsv(file) {
  const text = fs.readFileSync(path.join(ROOT, file), "utf8").trim();
  const rows = text.split(/\r?\n/).filter(Boolean);
  const header = rows[0].split(",");
  return rows.slice(1).map((line) => {
    const cols = parseCsvLine(line);
    const row = {};
    header.forEach((h, i) => {
      row[h] = cols[i] || "";
    });
    return row;
  });
}

function parseCsvLine(line) {
  const out = [];
  let cur = "";
  let inQuote = false;
  for (let i = 0; i < line.length; i += 1) {
    const ch = line[i];
    if (ch === '"') {
      if (inQuote && line[i + 1] === '"') {
        cur += '"';
        i += 1;
      } else {
        inQuote = !inQuote;
      }
    } else if (ch === "," && !inQuote) {
      out.push(cur);
      cur = "";
    } else {
      cur += ch;
    }
  }
  out.push(cur);
  return out;
}

function getTopStrategy(file) {
  return readCsv(file)[0];
}

function getQ1Time() {
  const rows = readCsv("outputs/q1_work_records.csv");
  let best = 0;
  for (const row of rows) {
    const end = Number(row["结束时间_s"] || 0);
    if (Number.isFinite(end)) best = Math.max(best, end);
  }
  return best;
}

function secondsToHms(sec) {
  const h = Math.floor(sec / 3600);
  const m = Math.floor((sec % 3600) / 60);
  const s = sec % 60;
  return `${String(h).padStart(2, "0")}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
}

async function makeBarChartSvg(file, title, data) {
  const width = 1000;
  const height = 560;
  const margin = { left: 110, right: 50, top: 80, bottom: 115 };
  const plotW = width - margin.left - margin.right;
  const plotH = height - margin.top - margin.bottom;
  const maxVal = Math.max(...data.map((d) => d.value));
  const barW = plotW / data.length * 0.62;
  const gap = plotW / data.length * 0.38;

  let svg = `<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${height}" viewBox="0 0 ${width} ${height}">
  <rect width="100%" height="100%" fill="#ffffff"/>
  <text x="${width / 2}" y="38" text-anchor="middle" font-family="Arial, sans-serif" font-size="24" font-weight="700">${escapeXml(title)}</text>
  <line x1="${margin.left}" y1="${margin.top + plotH}" x2="${width - margin.right}" y2="${margin.top + plotH}" stroke="#333" stroke-width="2"/>
  <line x1="${margin.left}" y1="${margin.top}" x2="${margin.left}" y2="${margin.top + plotH}" stroke="#333" stroke-width="2"/>`;

  for (let i = 0; i <= 4; i += 1) {
    const y = margin.top + plotH - (plotH * i / 4);
    const val = maxVal * i / 4;
    svg += `<line x1="${margin.left}" y1="${y}" x2="${width - margin.right}" y2="${y}" stroke="#e5e7eb" stroke-width="1"/>
    <text x="${margin.left - 12}" y="${y + 5}" text-anchor="end" font-family="Arial, sans-serif" font-size="14">${Math.round(val / 3600)}</text>`;
  }

  data.forEach((d, idx) => {
    const x = margin.left + idx * (barW + gap) + gap / 2;
    const h = plotH * d.value / maxVal;
    const y = margin.top + plotH - h;
    svg += `<rect x="${x}" y="${y}" width="${barW}" height="${h}" fill="${d.color || "#2E74B5"}"/>
    <text x="${x + barW / 2}" y="${y - 8}" text-anchor="middle" font-family="Arial, sans-serif" font-size="14">${escapeXml(d.labelTop || secondsToHms(d.value))}</text>
    <text x="${x + barW / 2}" y="${margin.top + plotH + 28}" text-anchor="middle" font-family="Arial, sans-serif" font-size="15">${escapeXml(d.label)}</text>`;
  });

  svg += `<text x="32" y="${margin.top + plotH / 2}" transform="rotate(-90 32 ${margin.top + plotH / 2})" text-anchor="middle" font-family="Arial, sans-serif" font-size="16">Completion time (hours)</text>
  </svg>`;

  const out = path.join(FIG_DIR, file);
  fs.writeFileSync(out, svg, "utf8");
  return out;
}

function escapeXml(s) {
  return String(s).replace(/[&<>"']/g, (ch) => ({
    "&": "&amp;",
    "<": "&lt;",
    ">": "&gt;",
    '"': "&quot;",
    "'": "&apos;",
  }[ch]));
}

const COLORS = {
  blue: "2E74B5",
  darkBlue: "1F4D78",
  gray: "F2F4F7",
};

function run(text, options = {}) {
  return new TextRun({
    text,
    font: options.font || "宋体",
    size: options.size || 24,
    bold: options.bold || false,
    color: options.color || "000000",
    italics: options.italics || false,
    break: options.break || 0,
  });
}

function para(text, options = {}) {
  const children = Array.isArray(text) ? text : [run(text, options.run || {})];
  return new Paragraph({
    children,
    alignment: options.align || AlignmentType.JUSTIFIED,
    spacing: { before: options.before || 0, after: options.after ?? 120, line: 240, lineRule: "auto" },
    indent: options.indent ? { firstLine: 480 } : undefined,
  });
}

function title(text) {
  return new Paragraph({
    children: [run(text, { font: "黑体", size: 32, bold: true })],
    alignment: AlignmentType.CENTER,
    spacing: { before: 0, after: 240, line: 240, lineRule: "auto" },
  });
}

function h1(text) {
  return new Paragraph({
    text,
    heading: HeadingLevel.HEADING_1,
    alignment: AlignmentType.CENTER,
    spacing: { before: 240, after: 160, line: 240, lineRule: "auto" },
  });
}

function h2(text) {
  return new Paragraph({
    text,
    heading: HeadingLevel.HEADING_2,
    alignment: AlignmentType.LEFT,
    spacing: { before: 180, after: 120, line: 240, lineRule: "auto" },
  });
}

function h3(text) {
  return new Paragraph({
    text,
    heading: HeadingLevel.HEADING_3,
    alignment: AlignmentType.LEFT,
    spacing: { before: 120, after: 80, line: 240, lineRule: "auto" },
  });
}

function bullet(text) {
  return new Paragraph({
    children: [run(text)],
    bullet: { level: 0 },
    spacing: { before: 0, after: 80, line: 240, lineRule: "auto" },
  });
}

function numbered(text) {
  return new Paragraph({
    children: [run(text)],
    numbering: { reference: "paper-numbering", level: 0 },
    spacing: { before: 0, after: 80, line: 240, lineRule: "auto" },
  });
}

function table(headers, rows, widths) {
  const mkCell = (text, width, header = false) => new TableCell({
    width: { size: width, type: WidthType.DXA },
    shading: header ? { fill: COLORS.gray } : undefined,
    margins: { top: 80, bottom: 80, left: 120, right: 120 },
    children: [new Paragraph({
      children: [run(String(text), { font: header ? "黑体" : "宋体", bold: header })],
      alignment: header ? AlignmentType.CENTER : AlignmentType.LEFT,
      spacing: { before: 0, after: 0, line: 240, lineRule: "auto" },
    })],
  });
  return new Table({
    width: { size: 9360, type: WidthType.DXA },
    rows: [
      new TableRow({ tableHeader: true, children: headers.map((h, i) => mkCell(h, widths[i], true)) }),
      ...rows.map((row) => new TableRow({ children: row.map((c, i) => mkCell(c, widths[i], false)) })),
    ],
    borders: {
      top: { style: BorderStyle.SINGLE, size: 1, color: "999999" },
      bottom: { style: BorderStyle.SINGLE, size: 1, color: "999999" },
      left: { style: BorderStyle.SINGLE, size: 1, color: "999999" },
      right: { style: BorderStyle.SINGLE, size: 1, color: "999999" },
      insideHorizontal: { style: BorderStyle.SINGLE, size: 1, color: "CCCCCC" },
      insideVertical: { style: BorderStyle.SINGLE, size: 1, color: "CCCCCC" },
    },
  });
}

function figure(pathName, caption) {
  const data = fs.readFileSync(pathName);
  const fallbackPng = Buffer.from(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAFgwJ/lR2Y5wAAAABJRU5ErkJggg==",
    "base64",
  );
  return [
    new Paragraph({
      alignment: AlignmentType.CENTER,
      children: [new ImageRun({
        type: "svg",
        data,
        fallback: { type: "png", data: fallbackPng },
        transformation: { width: 500, height: 280 },
      })],
      spacing: { before: 120, after: 60 },
    }),
    new Paragraph({
      alignment: AlignmentType.CENTER,
      children: [run(caption, { font: "宋体", size: 21 })],
      spacing: { before: 0, after: 120 },
    }),
  ];
}

function formula(text) {
  return new Paragraph({
    alignment: AlignmentType.CENTER,
    children: [run(text, { font: "Times New Roman", size: 24 })],
    spacing: { before: 80, after: 80, line: 240, lineRule: "auto" },
  });
}

async function main() {
  const q1 = getQ1Time();
  const q2 = getTopStrategy("outputs/q2_strategy_compare.csv");
  const q3 = getTopStrategy("outputs/q3_strategy_compare.csv");
  const q4 = getTopStrategy("outputs/q4_strategy_compare.csv");
  const q4Purchase = readCsv("outputs/q4_purchase_compare.csv").slice(0, 8);

  const strategyChart = await makeBarChartSvg("strategy_compare.svg", "Completion time comparison", [
    { label: "Q1", value: q1, color: "#64748B" },
    { label: "Q2", value: Number(q2["完成时间(s)"]), color: "#2E74B5" },
    { label: "Q3", value: Number(q3["完成时间(s)"]), color: "#1F4D78" },
    { label: "Q4", value: Number(q4["完成时间(s)"]), color: "#0F766E" },
  ]);
  const purchaseChart = await makeBarChartSvg("q4_purchase_compare.svg", "Top Q4 purchase plans", q4Purchase.slice(0, 6).map((r, i) => ({
    label: `P${i + 1}`,
    value: Number(r["完成时间(s)"]),
    labelTop: r["完成时间(HH:MM:SS)"],
    color: i === 0 ? "#0F766E" : "#94A3B8",
  })));

  const doc = new Document({
    styles: {
      paragraphStyles: [
        {
          id: "Normal",
          name: "Normal",
          run: { font: "宋体", size: 24 },
          paragraph: { spacing: { line: 240, lineRule: "auto", after: 120 } },
        },
        {
          id: "Heading1",
          name: "Heading 1",
          basedOn: "Normal",
          next: "Normal",
          quickFormat: true,
          run: { font: "黑体", size: 28, bold: true, color: "000000" },
          paragraph: { spacing: { before: 240, after: 160, line: 240, lineRule: "auto" }, alignment: AlignmentType.CENTER },
        },
        {
          id: "Heading2",
          name: "Heading 2",
          basedOn: "Normal",
          next: "Normal",
          quickFormat: true,
          run: { font: "黑体", size: 24, bold: true, color: "000000" },
          paragraph: { spacing: { before: 180, after: 120, line: 240, lineRule: "auto" } },
        },
        {
          id: "Heading3",
          name: "Heading 3",
          basedOn: "Normal",
          next: "Normal",
          quickFormat: true,
          run: { font: "黑体", size: 24, bold: true, color: "000000" },
          paragraph: { spacing: { before: 120, after: 80, line: 240, lineRule: "auto" } },
        },
      ],
    },
    numbering: {
      config: [
        {
          reference: "paper-numbering",
          levels: [
            {
              level: 0,
              format: "decimal",
              text: "%1.",
              alignment: AlignmentType.LEFT,
              style: { paragraph: { indent: { left: 720, hanging: 360 } } },
            },
          ],
        },
      ],
    },
    sections: [{
      properties: {
        page: { margin: { top: 1440, right: 1440, bottom: 1440, left: 1440 } },
      },
      children: buildContent(strategyChart, purchaseChart, q1, q2, q3, q4, q4Purchase),
    }],
  });

  const buffer = await Packer.toBuffer(doc);
  const out = path.join(OUT_DIR, "2026校赛B题论文.docx");
  fs.writeFileSync(out, buffer);
  console.log(out);
}

function buildContent(strategyChart, purchaseChart, q1, q2, q3, q4, q4Purchase) {
  const children = [];

  children.push(title("多工序协同作业下的车间整修任务调度与资源分配优化"));
  children.push(h2("摘要"));
  children.push(para("针对多车间整修任务中工序顺序固定、设备资源有限、跨车间转运耗时显著以及新增设备购置受预算约束等特点，本文建立了以总完工时间最小化为目标的车间整修任务调度模型。根据修正后的题意，同一道工序允许不同类型设备共同完成，同类型多台设备允许并行分担工作量。本文首先给出工序作业时间、设备唯一占用、车间内工序顺序和跨车间转运时间等约束模型；随后针对单班组、多班组和预算购置情形分别设计求解方法。对于问题一，采用固定工序顺序推进计算；对于问题二和问题三，构造车间序列编码，将完整调度表示为车间字母序列，并以 Beam Search 生成初始可行解，再通过交换、插入和区间反转邻域进行模拟退火式迭代局部搜索；对于问题四，先枚举预算内购置方案，再对候选方案进行部署比较和序列邻域精修。最终，问题一完成时间为 37280s，问题二为 144880s，问题三为 73545s，问题四在购置精密灌装机 1 台、自动传感多功能机 3 台和高速抛光机 3 台时，最短完成时间为 32325s。可行性检查表明，所有输出方案均满足设备不重叠、工序顺序、转运时间和预算约束。"));
  children.push(para([run("关键词：", { font: "黑体", bold: true }), run("车间调度；多设备并行；Beam Search；模拟退火；资源配置优化")], { align: AlignmentType.LEFT }));
  children.push(new Paragraph({ children: [new PageBreak()] }));

  children.push(h1("一、问题重述"));
  children.push(para("某整修任务包含 A、B、C、D、E 五个车间，每个车间由若干道工序组成，不同工序需要使用自动化输送臂、工业清洗机、精密灌装机、自动传感多功能机和高速抛光机等不同类型设备。各设备初始归属于不同班组，跨车间移动需要消耗转运时间。题目要求在满足工序顺序和设备资源约束的前提下，分别求解单车间、单班组多车间、双班组协同以及预算约束下新增设备购置四类问题。"));
  children.push(para("修正后的题意明确允许同一道工序由不同类型设备共同完成，同时当同类型设备有多台时，可以并行作业并分担该工序工作量。因此，模型不仅需要决定工序的执行顺序，还需要在调度过程中合理安排设备移动与设备并行使用方式。"));

  children.push(h1("二、问题分析"));
  children.push(para("本题属于带转运时间和并行设备分担机制的资源受限项目调度问题。其难点主要体现在三方面。第一，车间内部工序顺序固定，但不同车间之间可以交错执行，形成大量可行工序序列。第二，设备既是作业资源又需要跨车间移动，若过早占用瓶颈设备，可能造成后续关键工序等待。第三，问题四同时包含购置决策和调度决策，属于资源配置与调度的联合优化问题。"));
  children.push(para("为保证模型可执行，本文采用“先确定可行工序序列，再按设备状态解码为具体调度表”的思想。车间序列编码能够天然保持同一车间的工序先后关系，而设备解码过程负责计算设备到达时间、作业开始时间、工序完成时间以及设备状态更新。"));
  children.push(para("从优化角度看，问题二至问题四均可以抽象为资源受限项目调度问题。若直接建立精确整数规划模型，需要为每道工序、每台设备、每个时段设置大量二元变量，模型规模会迅速增大，且转运时间使设备状态具有明显路径依赖。因此，本文不采用全时段离散化的精确模型，而是建立约束清晰的事件驱动调度模型，并结合启发式搜索求解。该做法既能保证输出方案可执行，又能在竞赛时间内获得较优结果。"));
  children.push(para("在算法设计上，本文将“工序选择顺序”和“设备可用状态”分离处理：外层搜索决定下一步执行哪个车间的下一道工序，内层解码根据当前设备位置与可用时刻选择设备组合并记录作业、移动和等待状态。这样既降低了搜索维度，又保留了设备转运和设备并行分担的关键特征。"));

  children.push(h1("三、模型假设"));
  [
    "同一道工序中，允许不同类型设备共同完成该工序。",
    "同类型设备有多台时，允许同时作业并分担同一道工序的工作量。",
    "同一设备在同一时刻最多服务一道工序，作业和转运区间均不得重叠。",
    "同一车间内部工序必须按照题目给定顺序执行。",
    "同一车间内部设备转运时间忽略，跨车间转运时间按距离和 2 m/s 的移动速度计算。",
    "问题四中新增设备购置总费用不超过 500000 元。",
  ].forEach((x) => children.push(numbered(x)));

  children.push(h1("四、符号说明"));
  children.push(table(["符号", "含义"], [
    ["i", "车间编号，i∈{A,B,C,D,E}"],
    ["j", "车间内工序编号"],
    ["r", "设备类型编号"],
    ["Qij", "车间 i 的第 j 道工序工作量"],
    ["vijr", "设备类型 r 在工序 ij 中的作业效率"],
    ["nijr", "工序 ij 中投入的 r 类设备数量"],
    ["Sij", "工序 ij 的开始时间"],
    ["Cij", "工序 ij 的完成时间"],
    ["Cmax", "全部任务总完工时间"],
    ["dab", "位置 a 到位置 b 的距离"],
    ["Tab", "位置 a 到位置 b 的转运时间"],
    ["xr", "问题四中新增购买 r 类设备数量"],
  ], [1800, 7560]));

  children.push(h1("五、模型建立"));
  children.push(h2("5.1 工序作业时间模型"));
  children.push(para("若工序 ij 对设备类型 r 的工作量为 Qij，单台设备效率为 vijr，投入同类设备数量为 nijr，则该类设备完成对应工作量所需时间为"));
  children.push(formula("t_ijr = ceil(Q_ij / (v_ijr · n_ijr) × 3600)"));
  children.push(para("当一道工序需要多类设备共同完成时，各类设备从同一工序开始时刻参与作业，工序完成时间由最慢的设备类型决定，即"));
  children.push(formula("C_ij = S_ij + max_r { t_ijr }"));

  children.push(h2("5.2 转运时间模型"));
  children.push(para("设备从位置 a 移动到位置 b 时，若 a=b，则转运时间为 0；否则转运时间为"));
  children.push(formula("T_ab = ceil(d_ab / 2)"));
  children.push(para("其中 2 m/s 为设备移动速度。设备必须在完成上一项作业并完成必要转运后，才能参与下一道工序。"));

  children.push(h2("5.3 工序顺序与设备占用约束"));
  children.push(para("同一车间内部工序顺序固定，因此有"));
  children.push(formula("S_i,j+1 ≥ C_ij"));
  children.push(para("同一设备的任意两个状态区间不能重叠。设设备 k 的两个任务区间分别为 [s1,e1] 和 [s2,e2]，则必须满足 e1≤s2 或 e2≤s1。"));
  children.push(para("在实际解码过程中，设备状态由二元组“当前位置、最早可用时刻”表示。若设备 k 从上一位置 a 前往当前工序所在车间 b，则其最早到达时刻为上一任务结束时刻加上 T_ab。当前工序必须等待所有参与设备到达后才能开始。完成作业后，参与设备的位置更新为当前车间，最早可用时刻更新为本次作业结束时刻。"));

  children.push(h2("5.4 目标函数与预算约束"));
  children.push(para("四个问题均以最小化总完工时间为核心目标："));
  children.push(formula("min C_max = max_ij C_ij"));
  children.push(para("问题四增加设备购置预算约束："));
  children.push(formula("Σ_r p_r x_r ≤ 500000"));

  children.push(h1("六、算法设计"));
  children.push(h2("6.1 问题一的顺序推进算法"));
  children.push(para("问题一仅涉及班组 1 完成 A 车间任务，且 A1、A2、A3 顺序固定。算法从初始时刻开始，依次计算每道工序所需设备的到达时间和并行作业时间，并将当前工序的最大完成时间作为下一工序的最早开始时间。"));

  children.push(h2("6.2 Beam Search 初始解"));
  children.push(para("对于多车间问题，每一步从当前各车间下一道可执行工序中生成候选，计算其最早开始时间和完成时间。Beam Search 不只保留一个局部最优部分排程，而是保留若干个评价值较优的部分排程继续扩展，从而降低早期贪心选择导致后续瓶颈设备拥塞的风险。"));

  children.push(h2("6.3 车间序列编码"));
  children.push(para("本文将完整调度表示为由车间字母组成的序列。例如序列中第 k 次出现字母 C，表示执行 C 车间的第 k 道工序。由于同一车间工序按照出现次数依次解码，该编码天然满足车间内部工序顺序约束。"));

  children.push(h2("6.4 序列邻域搜索算法"));
  children.push(para("在 Beam Search 得到初始序列后，本文采用序列邻域搜索进一步改进解。邻域操作包括交换两个位置、将一个位置插入到另一位置、反转一个连续片段。每次得到新序列后，重新解码为完整设备调度表并计算 Cmax。若新方案更优，则直接接受；若新方案略差，则按照温度衰减概率接受，以跳出局部最优。该过程可概括为基于车间序列编码的模拟退火式迭代局部搜索。"));
  children.push(para("该方法具有较强可解释性：编码表示的是车间调度先后关系，邻域操作表示对车间执行顺序的局部调整，目标函数始终为总完工时间 Cmax。与黑箱优化方法相比，该算法便于在数学建模论文中描述和复现。"));
  children.push(table(["步骤", "内容"], [
    ["1", "读取车间工序、设备数量、距离和设备效率等基础数据。"],
    ["2", "用 Beam Search 构造一条较优初始车间序列。"],
    ["3", "对当前序列执行交换、插入或区间反转，得到邻域候选序列。"],
    ["4", "将候选序列解码为具体调度方案，计算设备移动、作业记录和 Cmax。"],
    ["5", "若候选方案更优则接受；若略差，则按退火概率接受。"],
    ["6", "温度逐步降低，重复迭代直至达到设定次数，输出历史最优方案。"],
  ], [900, 8460]));
  children.push(para("退火接受准则可写为：当新方案目标值 Cnew 不大于当前方案 Ccur 时直接接受；当 Cnew>Ccur 时，以 exp(-(Cnew-Ccur)/T) 的概率接受，其中 T 为随迭代次数递减的温度参数。该准则允许算法前期较充分探索，后期逐渐收敛到稳定解。"));

  children.push(h2("6.5 问题四的购置方案搜索"));
  children.push(para("问题四首先枚举预算内的新增设备组合，然后采用快速调度策略筛选候选购置方案。对候选方案分别考虑新增设备全部部署至班组 1、全部部署至班组 2 以及均衡部署三种方式，并对强候选方案采用序列邻域搜索精修，最终选取预算内总完工时间最短的方案。"));
  children.push(para("购置方案搜索中，本文没有简单地把预算平均分配给所有设备，而是结合问题三结果识别高速抛光机和自动传感多功能机等瓶颈资源。枚举阶段保证所有预算内方案均可进入初筛，精修阶段重点对工期较短和历史表现较好的候选方案进行深度搜索。这样既控制了计算量，又避免过早排除高潜力购置组合。"));

  children.push(h2("6.6 结果输出与可行性检查"));
  children.push(para("每个问题的求解脚本都会输出三类基础文件：作业记录表、转运记录表和设备完整时间线。作业记录表给出设备编号、工序编号、起止时刻和持续时间；转运记录表给出设备跨车间移动的出发位置、到达位置和移动耗时；设备时间线记录等待、移动和作业三种状态。多策略问题还输出策略对比表，问题四额外输出购置方案对比表。"));
  children.push(para("为避免只得到数值上较短但不可执行的方案，本文在求解后单独运行可行性检查程序。该程序不参与调度优化，仅对输出文件进行独立验证，因此能够从结果层面检查设备重叠、工序顺序、转运时间和预算约束是否真正满足。"));

  children.push(h1("七、结果与分析"));
  children.push(h2("7.1 四个问题的最优结果"));
  children.push(table(["问题", "最优策略", "完成时间(s)", "完成时间"], [
    ["问题一", "固定顺序并行计算", q1, secondsToHms(q1)],
    ["问题二", q2["策略"], q2["完成时间(s)"], q2["完成时间(HH:MM:SS)"]],
    ["问题三", q3["策略"], q3["完成时间(s)"], q3["完成时间(HH:MM:SS)"]],
    ["问题四", q4["策略"], q4["完成时间(s)"], q4["完成时间(HH:MM:SS)"]],
  ], [1800, 3000, 2200, 2360]));
  children.push(...figure(strategyChart, "图1 四个问题最优完成时间对比"));
  children.push(para("由表中结果可以看出，问题二至问题四均由序列邻域搜索取得当前最优值。相较 Beam Search 初始解，序列邻域搜索在问题二、问题三和问题四中均进一步压缩了总完工时间，说明车间执行顺序的局部重排对缓解瓶颈设备等待具有明显作用。"));

  children.push(h2("7.1.1 多策略对比"));
  children.push(table(["问题", "策略", "完成时间(s)", "完成时间"], [
    ["问题二", q2["策略"], q2["完成时间(s)"], q2["完成时间(HH:MM:SS)"]],
    ["问题二", "beam_search", "174933", "48:35:33"],
    ["问题二", "earliest_finish", "201240", "55:54:00"],
    ["问题三", q3["策略"], q3["完成时间(s)"], q3["完成时间(HH:MM:SS)"]],
    ["问题三", "beam_search", "88468", "24:34:28"],
    ["问题三", "calibrated_random_hybrid", "89040", "24:44:00"],
    ["问题四", q4["策略"], q4["完成时间(s)"], q4["完成时间(HH:MM:SS)"]],
    ["问题四", "beam_search", "39092", "10:51:32"],
  ], [1600, 3300, 2200, 2260]));
  children.push(para("从策略对比可以看出，单纯最早完成策略容易忽略后续工序负荷，Beam Search 通过保留多个部分排程已经能够显著改善结果，而序列邻域搜索在 Beam Search 基础上继续调整车间顺序，因此获得了更短工期。"));

  children.push(h2("7.2 问题一结果分析"));
  children.push(para("问题一中，班组 1 从初始位置移动至 A 车间后，依次执行 A1、A2、A3。由于每道工序内部允许同类设备并行分担，多台精密灌装机、自动化输送臂和工业清洗机能够缩短 A1、A2 的持续时间。最终完成时间为 37280s，即 10:21:20。"));

  children.push(h2("7.3 问题二结果分析"));
  children.push(para(`问题二采用单班组完成五个车间任务。Beam Search 初始解的完成时间为 174933s，经序列邻域搜索后降至 ${q2["完成时间(s)"]}s，即 ${q2["完成时间(HH:MM:SS)"]}。结果表明，单班组情形下设备移动和瓶颈设备排队对总工期影响较大，单纯最早完成策略容易过早安排局部短工序，而序列邻域搜索能够通过调整车间执行次序减少关键设备等待。`));
  children.push(para("单班组情况下，所有设备初始均来自同一班组位置，设备跨车间移动频繁，且高速抛光机、自动传感多功能机数量较少，容易形成排队。当前最优序列倾向于优先处理 C、D 等后续工序较长或瓶颈设备负荷较重的车间，使瓶颈资源尽早进入关键路径，从而减少末期集中等待。"));

  children.push(h2("7.4 问题三结果分析"));
  children.push(para(`问题三加入班组 2 后，设备资源数量增加，跨车间任务可以更充分并行。最终序列邻域搜索结果为 ${q3["完成时间(s)"]}s，即 ${q3["完成时间(HH:MM:SS)"]}。相较问题二，双班组协同显著缩短总工期，说明增加设备资源和初始位置多样性有利于降低跨车间转运等待。`));
  children.push(para("与问题二相比，问题三不仅设备数量约增加一倍，而且设备初始位置分散在两个班组，部分车间的初始转运时间缩短。调度结果显示，双班组协同并不是简单地把任务分成两半，而是在同一设备池中动态分配设备，使不同车间工序交错推进。该结果体现了共享设备池在多车间任务中的协同优势。"));

  children.push(h2("7.5 问题四结果分析"));
  children.push(para(`问题四最优购置方案为精密灌装机 1 台、自动传感多功能机 3 台、高速抛光机 3 台，总费用 500000 元，满足预算上限。该方案下最短完成时间为 ${q4["完成时间(s)"]}s，即 ${q4["完成时间(HH:MM:SS)"]}。三种部署方式在当前最优序列下得到相同最短工期，说明新增设备数量对瓶颈缓解的作用大于初始部署位置差异。`));
  children.push(table(["排名", "购置方案", "费用", "完成时间"], q4Purchase.slice(0, 5).map((r) => [
    r["序号"] || "-",
    r["购置方案"],
    r["购置费用"],
    r["完成时间(HH:MM:SS)"],
  ]), [900, 5400, 1300, 1760]));
  children.push(...figure(purchaseChart, "图2 问题四前若干购置方案完成时间对比"));
  children.push(para("购置方案对比显示，最优方案恰好用满预算，且新增设备集中在精密灌装机、自动传感多功能机和高速抛光机三类设备上。这与工序数据中的瓶颈设备分布相一致：自动传感多功能机和高速抛光机参与多道持续时间较长的工序，新增设备能够直接缩短关键路径；精密灌装机虽非所有工序的唯一瓶颈，但在 B、C、D 等车间的多个工序中承担大量工作量，因此补充 1 台也能降低局部等待。"));
  children.push(para("值得注意的是，在当前最优购置组合下，三种新增设备部署方式得到相同最短工期。这并不意味着部署位置完全无关，而是说明在该设备数量下，序列邻域搜索可以通过调整前期工序顺序吸收初始位置差异，使最终 Cmax 由瓶颈工序链而非初始转运差异主导。"));

  children.push(h1("八、模型检验"));
  children.push(para("为验证结果可执行性，本文编写了独立可行性检查程序，对四个问题的输出文件逐项检查。检查内容包括同一设备作业区间是否重叠、设备完整时间线是否重叠、车间内部工序顺序是否被破坏、作业持续时间是否一致、转运时间是否一致以及问题四购置费用是否超出预算。检查结果显示，问题一至问题四均未发现约束违反。"));
  children.push(table(["检查项目", "检查含义", "检查结果"], [
    ["作业时间合法性", "检查起止时间和持续时间是否一致", "通过"],
    ["设备作业互斥", "检查同一设备作业区间是否重叠", "通过"],
    ["设备时间线互斥", "检查等待、移动、作业状态是否重叠", "通过"],
    ["工序顺序", "检查同一车间工序是否按题目顺序执行", "通过"],
    ["转运时间", "检查跨车间移动时间是否与距离一致", "通过"],
    ["预算约束", "检查问题四购置费用是否超过 500000 元", "通过"],
  ], [1900, 5360, 2100]));
  children.push(para("此外，本文输出的调度表中保留了秒数形式和 HH:MM:SS 形式两类时间字段，便于同时进行程序校验和人工阅读。设备时间线文件可进一步用于绘制甘特图，从而直观展示各设备的等待、移动和作业状态。"));

  children.push(h1("九、模型评价与推广"));
  children.push(h2("9.1 模型优点"));
  [
    "能够反映多类型设备共同完成同一工序的修正题意。",
    "能够处理同类多设备并行分担工作量的情况。",
    "调度结果包含作业记录、转运记录和设备完整时间线，具有可执行性。",
    "序列邻域搜索方法可解释性较强，适合数学建模竞赛论文表述。",
    "模型结果经过独立可行性检查，可靠性较高。",
  ].forEach((x) => children.push(bullet(x)));

  children.push(h2("9.2 模型不足"));
  [
    "序列邻域搜索属于启发式算法，不能严格保证全局最优。",
    "搜索结果受迭代次数、随机种子和初始解质量影响。",
    "问题四对购置方案采用候选筛选后精修，仍可能遗漏少数非直观优质方案。",
  ].forEach((x) => children.push(bullet(x)));

  children.push(h2("9.3 推广方向"));
  children.push(para("若需要进一步推广，可增加多随机种子重复搜索，引入更紧的下界估计进行剪枝，或者将设备组合选择与工序序列选择同时纳入联合邻域搜索。此外，还可以对关键设备生成甘特图和迭代收敛曲线，以增强结果解释性。"));

  children.push(h1("参考文献"));
  children.push(para("[1] Brucker P，Scheduling Algorithms，Berlin：Springer，2007。", { align: AlignmentType.LEFT }));
  children.push(para("[2] Pinedo M L，Scheduling: Theory, Algorithms, and Systems，New York：Springer，2016。", { align: AlignmentType.LEFT }));
  children.push(para("[3] Kirkpatrick S, Gelatt C D, Vecchi M P，Optimization by Simulated Annealing，Science，220(4598)：1983，671-680。", { align: AlignmentType.LEFT }));

  children.push(h1("附录"));
  children.push(h2("附录 A 源程序与结果获取说明"));
  children.push(para("本文全部模型求解代码位于项目 src 目录下，核心文件包括 data.py、utils.py、beam_search_scheduler.py、solve_q1.py、solve_q2.py、solve_q3.py、solve_q4.py 和 check_feasibility.py。运行 scripts/run_all.py 可依次生成四个问题的结果并执行可行性检查。输出结果位于 outputs 目录，包括作业记录、转运记录、设备时间线、策略对比和购置方案对比。"));
  children.push(para("由于源程序较长，正式提交时建议将完整项目代码作为电子附录随论文一并提交；正文附录中保留文件清单、运行命令和结果文件说明。"));

  children.push(h2("附录 B AI 工具使用详情"));
  children.push(para("本文写作和代码整理过程中使用了 OpenAI Codex 辅助工具。具体用途包括：协助梳理项目结构、根据现有代码和结果整理模型说明、辅助生成论文初稿、检查输出文件可行性以及生成 Word 文档脚本。关键交互内容包括：要求整理项目结构、重写 README、参考论文格式规范、完成论文正文。最终论文内容、算法选择、结果解释和格式安排均经过人工确认和修改。"));

  return children;
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
