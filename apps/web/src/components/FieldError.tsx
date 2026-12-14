export function FieldError({
  id,
  message,
  className = "mt-1 text-xs font-medium text-red-600",
}: {
  id?: string;
  message?: string | null;
  className?: string;
}) {
  if (!message) return null;
  return (
    <p id={id} role="alert" className={className}>
      {message}
    </p>
  );
}
