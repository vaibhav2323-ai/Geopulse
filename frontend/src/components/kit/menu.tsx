"use client";
// A list of actions at a button, after shadcn/ui on Radix. Arrow keys, letters and Escape work by themselves.
import * as M from "@radix-ui/react-dropdown-menu";
import type { ComponentProps } from "react";
import { cn } from "@/lib/cn";
import { portalRoot } from "./popover";

const ROW = "flex cursor-default select-none items-center gap-2 rounded-[4px] px-2 py-1.5 text-[13px] text-ink no-underline outline-none data-[disabled]:opacity-45 data-[highlighted]:bg-accent-wash data-[highlighted]:text-ink [&>svg]:size-4 [&>svg]:shrink-0 [&>svg]:text-muted";
export const Menu = M.Root;
export const MenuButton = M.Trigger;
export const MenuBody = ({ className, sideOffset = 4, ...rest }: ComponentProps<typeof M.Content>) => <M.Portal container={portalRoot()}><M.Content sideOffset={sideOffset} collisionPadding={12} className={cn("pop z-[65] max-h-[var(--radix-dropdown-menu-content-available-height)] min-w-44 overflow-auto p-1", className)} {...rest} /></M.Portal>;
export const MenuItem = ({ className, ...rest }: ComponentProps<typeof M.Item>) => <M.Item className={cn(ROW, className)} {...rest} />;
export const MenuLine = () => <M.Separator className="-mx-1 my-1 h-px bg-line" />;
export const MenuName = ({ className, ...rest }: ComponentProps<typeof M.Label>) => <M.Label className={cn("caption px-2 py-1", className)} {...rest} />;
