export type LanguageOption = {
  code: string;
  label: string;
  nativeLabel: string;
};

// Matches BCP-47 locales configured in app/services/llm/prompts.py.
export const SUPPORTED_LANGUAGES: readonly LanguageOption[] = [
  { code: "hi-IN", label: "Hindi", nativeLabel: "हिन्दी" },
  { code: "en-IN", label: "Indian English", nativeLabel: "English" },
  { code: "bn-IN", label: "Bengali", nativeLabel: "বাংলা" },
  { code: "ta-IN", label: "Tamil", nativeLabel: "தமிழ்" },
  { code: "te-IN", label: "Telugu", nativeLabel: "తెలుగు" },
  { code: "mr-IN", label: "Marathi", nativeLabel: "मराठी" },
  { code: "gu-IN", label: "Gujarati", nativeLabel: "ગુજરાતી" },
  { code: "kn-IN", label: "Kannada", nativeLabel: "ಕನ್ನಡ" },
  { code: "ml-IN", label: "Malayalam", nativeLabel: "മലയാളം" },
  { code: "pa-IN", label: "Punjabi", nativeLabel: "ਪੰਜਾਬੀ" },
  { code: "od-IN", label: "Odia", nativeLabel: "ଓଡ଼ିଆ" },
  { code: "as-IN", label: "Assamese", nativeLabel: "অসমীয়া" },
];

export const DEFAULT_LANGUAGE_CODE = "hi-IN";
