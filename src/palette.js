import { t, entryLabel } from "./i18n.js";

/**
 * 方块调色盘 UI：内置方块 + mod 方块、勾选白名单、生成后的使用数量。
 */
const KIND_ORDER = ["full", "slab", "stairs"];

export class PaletteManager {
  constructor({ list, search, allBtn, noneBtn, selectedText }) {
    this.list = list;
    this.search = search;
    this.allBtn = allBtn;
    this.noneBtn = noneBtn;
    this.selectedText = selectedText;
    this.entries = [];
    this.allowed = new Set();
    this.counts = {};
    this.filter = "";
    this.modResult = null;

    this.search.addEventListener("input", () => {
      this.filter = this.search.value.trim().toLowerCase();
      this.render();
    });
    this.allBtn.addEventListener("click", () => {
      for (const entry of this.filtered()) this.allowed.add(entry.id);
      this.updateSelected();
      this.render();
    });
    this.noneBtn.addEventListener("click", () => {
      for (const entry of this.filtered()) this.allowed.delete(entry.id);
      this.updateSelected();
      this.render();
    });
  }

  loadBuiltins(blocks) {
    this.entries = blocks.map((block) => ({ ...block, source: "builtin" }));
    this.allowed = new Set(this.entries.map((entry) => entry.id));
    this.updateSelected();
    this.render();
  }

  addMod(result) {
    this.removeMod(false);
    const known = new Set(this.entries.map((entry) => entry.id));
    const rows = [];
    for (const block of result.blocks) {
      if (known.has(block.id)) continue;
      known.add(block.id);
      rows.push({ ...block, source: "mod" });
      this.allowed.add(block.id);
    }
    this.entries = [...this.entries, ...rows];
    this.modResult = result;
    this.updateSelected();
    this.render();
    return rows.length;
  }

  removeMod(rerender = true) {
    if (this.modResult) {
      const ids = new Set(this.modResult.blocks.map((block) => block.id));
      this.entries = this.entries.filter((entry) => entry.source !== "mod");
      for (const id of ids) this.allowed.delete(id);
      this.counts = Object.fromEntries(
        Object.entries(this.counts).filter(([id]) => !ids.has(id))
      );
      this.modResult = null;
      this.updateSelected();
      if (rerender) this.render();
    }
  }

  filtered() {
    if (!this.filter) return this.entries;
    return this.entries.filter((entry) => {
      const haystack = `${entry.id} ${entry.label || ""} ${entry.labelZh || ""}`.toLowerCase();
      return haystack.includes(this.filter);
    });
  }

  updateSelected() {
    this.selectedText.textContent = t("palette.selected", {
      selected: this.allowed.size,
      total: this.entries.length,
    });
  }

  setCounts(counts) {
    this.counts = counts || {};
    for (const [id, value] of this.rowRefs || []) {
      const row = value.row;
      const countEl = value.count;
      const count = this.counts[id] || 0;
      if (count > 0) {
        row.classList.add("used");
        countEl.hidden = false;
        countEl.textContent = Number(count).toLocaleString("en-US");
      } else {
        row.classList.remove("used");
        countEl.hidden = true;
        countEl.textContent = "";
      }
    }
  }

  usedSummary(totalBlocks) {
    const usedKinds = Object.keys(this.counts).length;
    if (!usedKinds) return t("palette.usedEmpty");
    return t("palette.used", {
      types: usedKinds,
      blocks: Number(totalBlocks || 0).toLocaleString("en-US"),
    });
  }

  refreshLanguage() {
    this.updateSelected();
    this.render();
  }

  render() {
    const visible = this.filtered();
    const groups = new Map(KIND_ORDER.map((kind) => [kind, []]));
    for (const entry of visible) {
      const list = groups.get(entry.kind) || groups.get("full");
      list.push(entry);
    }
    for (const list of groups.values()) {
      list.sort((a, b) => {
        if (a.source !== b.source) return a.source === "mod" ? -1 : 1;
        return (a.label || a.id).localeCompare(b.label || b.id);
      });
    }

    const fragment = document.createDocumentFragment();
    this.rowRefs = new Map();
    let shown = 0;
    for (const kind of KIND_ORDER) {
      const list = groups.get(kind) || [];
      if (!list.length) continue;
      const title = document.createElement("div");
      title.className = "palette-group";
      title.textContent = t("palette.group", {
        kind: t(`palette.kind.${kind}`),
        count: list.length,
      });
      fragment.appendChild(title);
      for (const entry of list) {
        shown += 1;
        const row = document.createElement("label");
        row.className = "palette-row";
        if (entry.source === "mod") row.classList.add("mod");

        const checkbox = document.createElement("input");
        checkbox.type = "checkbox";
        checkbox.checked = this.allowed.has(entry.id);
        checkbox.addEventListener("change", () => {
          if (checkbox.checked) this.allowed.add(entry.id);
          else this.allowed.delete(entry.id);
          this.updateSelected();
        });

        const swatch = document.createElement("span");
        swatch.className = "swatch";
        swatch.style.background = `rgb(${entry.rgb?.join(",") || "150,150,150"})`;

        const name = document.createElement("span");
        name.className = "pname";
        name.textContent = entryLabel(entry);
        name.title = entry.id;

        const kindTag = document.createElement("span");
        kindTag.className = "pkind";
        kindTag.textContent = t(`palette.kind.${entry.kind}`);

        const countEl = document.createElement("span");
        countEl.className = "pcount";
        countEl.hidden = true;

        row.append(checkbox, swatch, name, kindTag);
        if (entry.source === "mod") {
          const modTag = document.createElement("span");
          modTag.className = "ptag";
          modTag.textContent = "MOD";
          row.append(modTag);
        }
        row.append(countEl);
        fragment.appendChild(row);
        this.rowRefs.set(entry.id, { row, count: countEl });
      }
    }

    this.list.replaceChildren(fragment);
    if (!shown) {
      const empty = document.createElement("div");
      empty.className = "palette-empty";
      empty.textContent = this.entries.length
        ? t("palette.empty")
        : t("palette.loading");
      this.list.appendChild(empty);
    }
    this.setCounts(this.counts);
  }
}
