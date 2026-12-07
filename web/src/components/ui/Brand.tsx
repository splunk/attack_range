export function Brand() {
  return (
    <div className="flex items-center gap-2.5">
      <span className="grid h-8 w-8 place-items-center rounded-md bg-primary text-[#04140C]" aria-hidden="true">
        <svg viewBox="0 0 24 24" className="h-4 w-4">
          <path fill="currentColor" d="M6 7.5h5.2v2.2H6V7.5Zm0 4.4h12v2.2H6v-2.2Z" />
        </svg>
      </span>
      <span className="text-sm font-semibold tracking-tight text-ink">Attack Range</span>
    </div>
  );
}
