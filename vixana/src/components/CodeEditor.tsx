import { useEffect, useRef } from "react";
import { defaultKeymap, history, historyKeymap, indentWithTab } from "@codemirror/commands";
import { markdown } from "@codemirror/lang-markdown";
import { python } from "@codemirror/lang-python";
import { HighlightStyle, bracketMatching, indentOnInput, syntaxHighlighting } from "@codemirror/language";
import { Compartment, EditorState, Prec } from "@codemirror/state";
import { EditorView, keymap, placeholder as placeholderExt } from "@codemirror/view";
import { tags as t } from "@lezer/highlight";

/** Syntax colouring close to a classic notebook, in muted tones that sit in the black-and-white Studio. */
const monochrome = HighlightStyle.define([
  { tag: [t.keyword, t.controlKeyword, t.definitionKeyword, t.moduleKeyword, t.operatorKeyword], fontWeight: "600", color: "var(--syn-keyword)" },
  { tag: [t.string, t.special(t.string)], color: "var(--syn-string)" },
  { tag: [t.comment, t.lineComment, t.blockComment], color: "var(--syn-comment)", fontStyle: "italic" },
  { tag: [t.number, t.bool, t.null], color: "var(--syn-number)" },
  { tag: [t.function(t.variableName), t.function(t.propertyName)], color: "var(--syn-function)" },
  { tag: [t.definition(t.variableName), t.definition(t.function(t.variableName)), t.className], fontWeight: "600", color: "var(--text)" },
  { tag: [t.propertyName, t.attributeName], color: "var(--text)" },
  { tag: [t.punctuation, t.bracket, t.operator], color: "var(--text-2)" },
  { tag: t.heading, fontWeight: "600" },
  { tag: t.emphasis, fontStyle: "italic" },
  { tag: t.strong, fontWeight: "700" },
  { tag: t.link, textDecoration: "underline" },
]);

export type EditorKeys = {
  onRun?: () => void; // Ctrl/Cmd+Enter
  onRunAdvance?: () => void; // Shift+Enter
  onSave?: () => void; // Ctrl/Cmd+S
  onEscape?: () => void;
};

export function CodeEditor({
  value,
  language,
  onChange,
  keys,
  autoFocus,
  placeholder,
}: {
  value: string;
  language: "python" | "markdown";
  onChange: (value: string) => void;
  keys?: EditorKeys;
  autoFocus?: boolean;
  placeholder?: string;
}) {
  const host = useRef<HTMLDivElement>(null);
  const view = useRef<EditorView | null>(null);
  const keysRef = useRef(keys);
  const changeRef = useRef(onChange);
  keysRef.current = keys;
  changeRef.current = onChange;
  const lang = useRef(new Compartment());

  useEffect(() => {
    const run = (fn?: () => void) => () => {
      fn?.();
      return Boolean(fn);
    };
    const state = EditorState.create({
      doc: value,
      extensions: [
        history(),
        indentOnInput(),
        bracketMatching(),
        EditorView.lineWrapping,
        syntaxHighlighting(monochrome),
        lang.current.of(language === "python" ? python() : markdown()),
        placeholder ? placeholderExt(placeholder) : [],
        Prec.highest(
          keymap.of([
            { key: "Shift-Enter", run: () => run(keysRef.current?.onRunAdvance)() },
            { key: "Mod-Enter", run: () => run(keysRef.current?.onRun)() },
            { key: "Mod-s", run: () => run(keysRef.current?.onSave)(), preventDefault: true },
            { key: "Escape", run: () => run(keysRef.current?.onEscape)() },
          ]),
        ),
        keymap.of([...defaultKeymap, ...historyKeymap, indentWithTab]),
        EditorView.updateListener.of((u) => {
          if (u.docChanged) changeRef.current(u.state.doc.toString());
        }),
      ],
    });
    const v = new EditorView({ state, parent: host.current! });
    view.current = v;
    if (autoFocus) v.focus();
    return () => v.destroy();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Outside changes (load, undo across cells) replace the document.
  useEffect(() => {
    const v = view.current;
    if (v && v.state.doc.toString() !== value) v.dispatch({ changes: { from: 0, to: v.state.doc.length, insert: value } });
  }, [value]);

  useEffect(() => {
    view.current?.dispatch({ effects: lang.current.reconfigure(language === "python" ? python() : markdown()) });
  }, [language]);

  useEffect(() => {
    if (autoFocus) view.current?.focus();
  }, [autoFocus]);

  return <div ref={host} className="cell-editor" />;
}
