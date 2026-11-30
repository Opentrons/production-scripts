/* Dice UI status — https://diceui.com/r/status.json */
import type * as React from "react";

import { mergeProps } from "@base-ui/react/merge-props";
import { useRender } from "@base-ui/react/use-render";
import { cva, type VariantProps } from "class-variance-authority";
import { cn } from "cn";

const statusVariants = cva(
  "inline-flex w-fit shrink-0 items-center gap-1.5 overflow-hidden rounded-full border px-2.5 py-1 text-xs font-medium whitespace-nowrap transition-colors",
  {
    variants: {
      variant: {
        default:
          "border-idle/40 bg-idle/10 text-idle-text **:data-[slot=status-indicator]:bg-idle",
        success:
          "border-completed/40 bg-completed/10 text-completed-text **:data-[slot=status-indicator]:bg-completed",
        error:
          "border-error/40 bg-error/10 text-error-text **:data-[slot=status-indicator]:bg-error",
        warning:
          "border-recovered/40 bg-recovered/10 text-recovered-text **:data-[slot=status-indicator]:bg-recovered",
        info: "border-live/40 bg-live/10 text-live-text **:data-[slot=status-indicator]:bg-live",
      },
    },
    defaultVariants: {
      variant: "default",
    },
  },
);

interface StatusProps
  extends
    VariantProps<typeof statusVariants>,
    React.ComponentProps<"div">,
    useRender.ComponentProps<"div"> {}

function Status(props: StatusProps) {
  const { className, variant = "default", render, ...rootProps } = props;

  return useRender({
    defaultTagName: "div",
    props: mergeProps<"div">(
      {
        className: cn(statusVariants({ variant }), className),
      },
      rootProps,
    ),
    render,
    state: {
      slot: "status",
      variant,
    },
  });
}

function StatusIndicator(
  props: React.ComponentProps<"div"> & { pulse?: boolean },
) {
  const { className, pulse = false, ...indicatorProps } = props;

  return (
    <div
      data-slot="status-indicator"
      {...indicatorProps}
      className={cn(
        "relative flex size-2 shrink-0 rounded-full",
        pulse &&
          "before:absolute before:inset-0 before:animate-ping before:rounded-full before:bg-inherit motion-reduce:before:hidden",
        "after:absolute after:inset-[2px] after:rounded-full after:bg-inherit",
        className,
      )}
    />
  );
}

function StatusLabel(props: React.ComponentProps<"div">) {
  const { className, ...labelProps } = props;

  return (
    <div
      data-slot="status-label"
      {...labelProps}
      className={cn("leading-none", className)}
    />
  );
}

export { Status, StatusIndicator, StatusLabel, statusVariants };
