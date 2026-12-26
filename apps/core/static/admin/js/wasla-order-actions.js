(() => {
    function init() {
        const form = document.getElementById('changelist-form');
        const eligibility = document.getElementById('order-action-eligibility');
        const select = form?.querySelector('select[name="action"]');
        if (!eligibility || !select) return;

        const placeholder = select.querySelector('option[value=""]');
        const defaultLabel = placeholder.textContent;
        const parse = (value) => new Set((value || '').split(/\s+/).filter(Boolean));

        function selectedActions() {
            if (form.querySelector('input[name="select_across"]')?.value === '1') {
                return parse(eligibility.dataset.allActions);
            }
            const checked = [...form.querySelectorAll('input.action-select:checked')];
            if (!checked.length) return new Set();
            const actions = checked.map((checkbox) => parse(
                checkbox.closest('tr')?.querySelector('[data-order-actions]')?.dataset.orderActions,
            ));
            return new Set([...actions[0]].filter((action) => actions.every((set) => set.has(action))));
        }

        function sync() {
            const allowed = selectedActions();
            let hasAction = false;
            for (const option of select.options) {
                if (option.value) {
                    option.disabled = !allowed.has(option.value);
                    hasAction ||= !option.disabled;
                }
            }
            if (select.value && !allowed.has(select.value)) {
                select.value = '';
                // Update Unfold's Alpine state so its Run button is hidden as well.
                select.dispatchEvent(new Event('change', { bubbles: true }));
            }
            placeholder.textContent = hasAction ? defaultLabel : eligibility.dataset.noActions;
            select.disabled = !hasAction;
        }

        // Django's select-all and clear-selection handlers update other checkboxes
        // programmatically, so recalculate after their click handlers finish.
        form.addEventListener('change', sync);
        form.addEventListener('click', (event) => {
            if (event.target.closest('input[type="checkbox"], .question a, .clear a')) {
                requestAnimationFrame(sync);
            }
        });
        form.addEventListener('submit', (event) => {
            if (!select.value || !selectedActions().has(select.value)) {
                event.preventDefault();
                sync();
            }
        });
        window.addEventListener('pageshow', () => requestAnimationFrame(sync));
        sync();
    }

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', init);
    } else {
        init();
    }
})();
