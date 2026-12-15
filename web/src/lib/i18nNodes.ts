import { Fragment, ReactNode, createElement } from 'react';
import { t } from './i18n';

/**
 * t() for a sentence with something drawn inside it:
 *   tNodes('Delete {name}?', { name: <strong>{room.number}</strong> })
 * so the Swahili text can put it where its grammar wants it.
 */
export function tNodes(text: string, nodes: Record<string, ReactNode>): ReactNode {
  return t(text).split(/(\{\w+\})/).map((part, i) => {
    const name = /^\{(\w+)\}$/.exec(part)?.[1];
    return createElement(Fragment, { key: i }, name && name in nodes ? nodes[name] : part);
  });
}
