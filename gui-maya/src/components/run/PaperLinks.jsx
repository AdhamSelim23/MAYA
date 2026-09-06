import { doiUrl, formatDoi, resolveSourceLink } from '../../utils/paperLinks.js';

export default function PaperLinks({ candidate, className = '', activeSource }) {
  if (!candidate) return null;

  const sourceLink = resolveSourceLink(candidate, activeSource);
  const doi = formatDoi(candidate.doi);
  const doiHref = doiUrl(candidate.doi);

  if (!sourceLink && !doi) return null;

  return (
    <div className={`maya-paper-links ${className}`.trim()}>
      {doi ? (
        <span className="maya-paper-doi">
          DOI:{' '}
          {doiHref ? (
            <a href={doiHref} target="_blank" rel="noreferrer">
              {doi}
            </a>
          ) : (
            doi
          )}
        </span>
      ) : null}
      {sourceLink ? (
        <a
          className="maya-paper-source-link maya-paper-arxiv-link"
          href={sourceLink.href}
          target="_blank"
          rel="noreferrer"
        >
          {sourceLink.label}
        </a>
      ) : null}
    </div>
  );
}
