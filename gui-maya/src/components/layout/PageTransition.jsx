export default function PageTransition({ pageKey, children }) {
  return (
    <div key={pageKey} className={`maya-page-view maya-page-view--${pageKey}`}>
      {children}
    </div>
  );
}
