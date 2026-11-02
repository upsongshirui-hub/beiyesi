import { python } from "@codemirror/lang-python";
import CodeMirror from "@uiw/react-codemirror";
const extensions = [python()];
export default function CodeEditor({
  value,
  onChange,
}: {
  value: string;
  onChange: (value: string) => void;
}) {
  return (
    <CodeMirror
      value={value}
      onChange={onChange}
      extensions={extensions}
      height="310px"
      theme="light"
      aria-label="Python 实验代码编辑器"
      basicSetup={{
        lineNumbers: true,
        foldGutter: true,
        autocompletion: true,
        highlightActiveLine: true,
      }}
    />
  );
}
