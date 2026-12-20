import { SUPPORTED_LANGUAGES } from "@/lib/languages";

type LanguageSelectorProps = {
  value: string;
  onChange: (languageCode: string) => void;
  disabled?: boolean;
};

export function LanguageSelector({ value, onChange, disabled = false }: LanguageSelectorProps) {
  return (
    <div className="flex items-center gap-2.5">
      <label
        htmlFor="language-select"
        className="text-xs font-medium uppercase tracking-wide text-slate-500"
      >
        Language
      </label>
      <select
        id="language-select"
        value={value}
        disabled={disabled}
        onChange={(event) => onChange(event.target.value)}
        className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm font-medium text-slate-800 shadow-xs transition focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-500/20 disabled:cursor-not-allowed disabled:bg-slate-100 disabled:text-slate-400"
      >
        {SUPPORTED_LANGUAGES.map((lang) => (
          <option key={lang.code} value={lang.code}>
            {lang.label} ({lang.nativeLabel})
          </option>
        ))}
      </select>
    </div>
  );
}
