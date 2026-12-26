export type LogoState = "idle" | "detonating" | "hostile" | "rolling_back";

const BLADE_PATH = "M32 0 L54.2 9.6 L57.6 17.6 H31.9 L20.4 29.1 V11.7 Z";

export function BlastApertureLogo({
  state = "idle",
  size = 24,
}: {
  state?: LogoState;
  size?: number;
}) {
  const bladeClass =
    state === "detonating"
      ? "origin-center animate-[spin_6s_linear_infinite]"
      : state === "rolling_back"
        ? "origin-center animate-[spin_0.6s_ease-out_reverse]"
        : "origin-center transition-transform duration-300";

  return (
    <svg width={size} height={size} viewBox="0 0 64 64" fill="none" aria-label="Bulkhead">
      <g className={bladeClass} fill="currentColor">
        <path d={BLADE_PATH} />
        <path d={BLADE_PATH} transform="rotate(90 32 32)" />
        <path d={BLADE_PATH} transform="rotate(180 32 32)" />
        <path d={BLADE_PATH} transform="rotate(270 32 32)" />
      </g>
      <path
        d="M32 21.9 L42.1 32 L32 42.1 L21.9 32 Z"
        fill="#FF4D00"
        className={state === "hostile" ? "animate-pulse" : ""}
      />
    </svg>
  );
}
