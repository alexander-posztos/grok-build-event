import { useState, type ComponentProps } from "react";
import { Icon } from "./icons";
import type { ScreenShareSurface } from "./livekitCall";

const SHARE_LABEL: Record<ScreenShareSurface, string> = {
  monitor: "Stop sharing screen",
  window: "Stop sharing window",
  browser: "Stop sharing tab",
  unknown: "Stop sharing",
};

// An icon-only toolbar button whose label is both its accessible name and an instant tooltip.
// The tooltip shows on hover and keyboard focus and hides from pointer press until the pointer leaves.
function RailButton({ label, ...button }: ComponentProps<"button"> & { label: string }) {
  const [pressed, setPressed] = useState(false);
  return (
    <span
      className="tip"
      data-tip={label}
      data-pressed={pressed || undefined}
      onPointerDown={() => setPressed(true)}
      onPointerLeave={() => setPressed(false)}
    >
      <button type="button" aria-label={label} {...button} />
    </span>
  );
}

type Props = {
  callStatus: "idle" | "connecting" | "connected" | "error";
  micEnabled: boolean;
  paused: boolean;
  shareSurface: ScreenShareSurface | null;
  // Number of items not crossed out, shown in the items drawer button tooltip.
  activeCount: number;
  // The sample board button only shows on an empty board.
  boardEmpty: boolean;
  itemsOpen: boolean;
  canExport: boolean;
  onStartCall: () => void;
  onToggleMic: () => void;
  onTogglePause: () => void;
  onToggleShare: () => void;
  onHangUp: () => void;
  onLoadSample: () => void;
  onToggleItems: () => void;
  onExport: () => void;
};

// The bottom toolbar: call controls while connected, the start call button otherwise, then
// the sample board, items drawer and export buttons.
export function ControlRail(props: Props) {
  const { callStatus, micEnabled, paused, shareSurface } = props;
  return (
    <div className="control-rail" role="toolbar" aria-label="Session controls">
      <span className={`status-dot ${callStatus}`} title={`Voice: ${callStatus}`} />
      {callStatus === "connected" ? (
        <>
          <RailButton
            className={`btn btn-icon ${micEnabled ? "btn-active" : "btn-muted"}`}
            onClick={props.onToggleMic}
            disabled={paused}
            label={micEnabled ? "Mute mic" : "Unmute mic"}
          >
            <Icon name={micEnabled ? "mic" : "micOff"} />
          </RailButton>
          <RailButton
            className={`btn btn-icon ${paused ? "btn-paused" : ""}`}
            onClick={props.onTogglePause}
            aria-pressed={paused}
            label={paused ? "Unmute all" : "Mute all"}
          >
            <Icon name={paused ? "play" : "pause"} />
          </RailButton>
          <RailButton
            className={`btn btn-icon ${shareSurface ? "btn-active" : ""}`}
            onClick={props.onToggleShare}
            label={shareSurface ? SHARE_LABEL[shareSurface] : "Share screen"}
          >
            <Icon name="screen" />
          </RailButton>
          <RailButton className="btn btn-icon btn-danger btn-hangup" onClick={props.onHangUp} label="End call">
            <Icon name="phone" />
          </RailButton>
        </>
      ) : (
        <RailButton
          className="btn btn-icon btn-primary"
          onClick={props.onStartCall}
          disabled={callStatus === "connecting"}
          label={callStatus === "connecting" ? "Connecting" : "Start call"}
        >
          <Icon name="phone" />
        </RailButton>
      )}

      {props.boardEmpty && (
        <RailButton className="btn btn-icon" onClick={props.onLoadSample} label="Sample board">
          <Icon name="sample" />
        </RailButton>
      )}

      <RailButton
        className={`btn btn-icon ${props.itemsOpen ? "btn-active" : ""}`}
        onClick={props.onToggleItems}
        aria-expanded={props.itemsOpen}
        label={`Items (${props.activeCount})`}
      >
        <Icon name="list" />
      </RailButton>

      <RailButton className="btn btn-icon" onClick={props.onExport} disabled={!props.canExport} label="Export Markdown">
        <Icon name="download" />
      </RailButton>
    </div>
  );
}
