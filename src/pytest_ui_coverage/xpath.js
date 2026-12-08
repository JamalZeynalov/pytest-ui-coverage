// Runs in the browser through locator.evaluate_all().
// Returns {url, inFrame, xpaths}: a short unique XPath for every matched element.
(elements) => {
    const ATTRIBUTES = ['data-test', 'data-testid', 'data-test-id', 'data-qa', 'data-cy', 'id', 'name',
        'aria-label', 'placeholder', 'title'];
    const MAX_ELEMENTS = 20;

    const literal = (value) => {
        if (!value.includes("'")) return `'${value}'`;
        if (!value.includes('"')) return `"${value}"`;
        return `concat('${value.split("'").join(`', "'", '`)}')`;
    };

    const isUnique = (xpath, el) => {
        try {
            const result = document.evaluate(xpath, document, null, XPathResult.ORDERED_NODE_SNAPSHOT_TYPE, null);
            return result.snapshotLength === 1 && result.snapshotItem(0) === el;
        } catch {
            return false;
        }
    };

    const build = (el) => {
        const tag = el.localName;
        if (!/^[a-z][a-z0-9-]*$/.test(tag)) return null; // svg:..., custom namespaces

        for (const attribute of ATTRIBUTES) {
            const value = el.getAttribute(attribute);
            if (!value || value.length > 80) continue;
            const xpath = `//${tag}[@${attribute}=${literal(value)}]`;
            if (isUnique(xpath, el)) return xpath;
        }

        // Radio buttons and checkboxes share a name: tell them apart by value.
        const name = el.getAttribute('name');
        const value = el.getAttribute('value');
        if (name && value && value.length <= 80) {
            const xpath = `//${tag}[@name=${literal(name)} and @value=${literal(value)}]`;
            if (isUnique(xpath, el)) return xpath;
        }

        const text = (el.textContent || '').trim().replace(/\s+/g, ' ');
        if (text && text.length <= 50) {
            const xpath = `//${tag}[normalize-space()=${literal(text)}]`;
            if (isUnique(xpath, el)) return xpath;
        }

        // Path from the closest ancestor with a unique id, or from <html>.
        const steps = [];
        for (let node = el; node && node !== document.documentElement; node = node.parentElement) {
            const id = node.getAttribute('id');
            if (id && isUnique(`//*[@id=${literal(id)}]`, node)) {
                return `//*[@id=${literal(id)}]${steps.length ? '/' + steps.join('/') : ''}`;
            }
            const parent = node.parentElement;
            if (!parent) return null; // detached or inside a shadow root: XPath can't reach it
            const siblings = [...parent.children].filter((child) => child.localName === node.localName);
            steps.unshift(siblings.length > 1 ? `${node.localName}[${siblings.indexOf(node) + 1}]` : node.localName);
        }
        return `/html/${steps.join('/')}`;
    };

    return {
        url: location.href,
        inFrame: window.top !== window,
        xpaths: elements.slice(0, MAX_ELEMENTS).map(build).filter(Boolean),
    };
}
