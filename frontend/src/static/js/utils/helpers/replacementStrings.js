// check templates/config/installation/translations.html for more

import { format } from 'timeago.js';

export function replaceString(word) {
    if (!window.REPLACEMENTS) {
        return word;
    }

    let result = word;

    for (const [search, replacement] of Object.entries(window.REPLACEMENTS)) {
        result = result.split(search).join(replacement);
    }

    return result;
}

const TIME_AGO_RE = /^(\d+) (second|minute|hour|day|week|month|year)(s?) ago$/;

export function formatTimeAgo(date) {
    const text = format(date);
    const match = TIME_AGO_RE.exec(text);
    const template = match && window.REPLACEMENTS?.[`${match[2]}${match[3]} ago`];

    if (template && template.includes('{n}')) {
        return template.replace('{n}', match[1]);
    }

    return replaceString(text);
}
