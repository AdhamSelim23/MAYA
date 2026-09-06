export function fulltextAccessLabel(access) {
  switch (access) {
    case "abstract_only":
      return "Abstract only";
    case "pdf_download_failed":
      return "PDF unavailable";
    case "text_extraction_failed":
      return "Text not extracted";
    default:
      return null;
  }
}
