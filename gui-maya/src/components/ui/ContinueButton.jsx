export default function ContinueButton({
  children = 'Ready to continue >',
  disabled,
  type = 'button',
  onClick,
}) {
  return (
    <button type={type} className="maya-continue-btn" disabled={disabled} onClick={onClick}>
      {children}
    </button>
  );
}
