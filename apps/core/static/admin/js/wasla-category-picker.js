// Cascading category picker for the product form.
//
// The real <select name="category"> stays in the form (hidden) and keeps the
// submitted value. One visible select is shown per tree level: picking a
// category that has subcategories reveals the next level. Without JavaScript
// the original select is used as-is.
document.addEventListener("DOMContentLoaded", () => {
    const source = document.querySelector('select[name="category"]');
    const treeData = document.getElementById("wasla-category-tree");
    const strings = document.getElementById("wasla-category-picker");

    if (!source || !treeData || !strings) {
        return;
    }

    const nodes = JSON.parse(treeData.textContent);
    const nodesById = new Map();
    const childrenByParent = new Map();

    nodes.forEach((node) => {
        nodesById.set(String(node.id), node);

        const parentKey = node.parent === null ? "" : String(node.parent);

        if (!childrenByParent.has(parentKey)) {
            childrenByParent.set(parentKey, []);
        }

        childrenByParent.get(parentKey).push(node);
    });

    // Unfold wraps each select (with its chevron icon) in a styled container.
    const sourceWrapper = source.parentElement;
    const container = document.createElement("div");
    container.className = "wasla-category-picker";
    sourceWrapper.after(container);
    sourceWrapper.hidden = true;
    source.tabIndex = -1;

    const label = document.querySelector(`label[for="${source.id}"]`);

    const pathTo = (id) => {
        const path = [];
        let node = nodesById.get(String(id));

        while (node) {
            path.unshift(String(node.id));
            node = node.parent === null
                ? undefined
                : nodesById.get(String(node.parent));
        }

        return path;
    };

    const buildLevel = (parentKey, selectedId, depth) => {
        const wrapper = sourceWrapper.cloneNode(true);
        wrapper.hidden = false;

        const select = wrapper.querySelector("select");
        select.removeAttribute("name");
        select.removeAttribute("required");
        select.id = `${source.id}_level_${depth}`;
        select.tabIndex = 0;
        select.dataset.depth = String(depth);
        select.setAttribute(
            "aria-label",
            depth === 0 ? strings.dataset.categoryLabel : strings.dataset.subcategoryLabel
        );
        select.replaceChildren(
            new Option(
                depth === 0
                    ? strings.dataset.categoryPlaceholder
                    : strings.dataset.subcategoryPlaceholder,
                ""
            )
        );

        childrenByParent.get(parentKey).forEach((node) => {
            select.append(new Option(node.title, String(node.id)));
        });

        select.value = selectedId || "";
        select.addEventListener("change", () => onChange(depth, select.value));

        if (depth > 0) {
            wrapper.classList.add("wasla-category-level");
        }

        container.append(wrapper);
        return select;
    };

    const render = (path) => {
        container.replaceChildren();

        let parentKey = "";
        let depth = 0;

        while (childrenByParent.has(parentKey)) {
            const selectedId = path[depth];
            buildLevel(parentKey, selectedId, depth);

            if (!selectedId) {
                break;
            }

            parentKey = selectedId;
            depth += 1;
        }

        if (label) {
            label.htmlFor = `${source.id}_level_0`;
        }
    };

    const onChange = (depth, value) => {
        const path = Array.from(
            container.querySelectorAll("select"),
            (select) => select.value
        ).slice(0, depth);

        if (value) {
            path.push(value);
        }

        // Submit the deepest selection; the server asks for a subcategory
        // when a category that has children is left selected.
        source.value = path.length ? path[path.length - 1] : "";
        source.dispatchEvent(new Event("change", { bubbles: true }));
        render(path);

        const next = container.querySelector(
            `select[data-depth="${depth + 1}"]`
        );

        if (next) {
            next.focus();
        }
    };

    render(source.value ? pathTo(source.value) : []);
});
