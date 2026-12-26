"use client";

import { InlineSpinner } from "@/components/inline-spinner";
import { AlertDialog, Button } from "@heroui/react";

export interface ConfirmDeleteButtonProps {
  itemName: string;
  itemKind: string;
  isPending?: boolean;
  isDisabled?: boolean;
  /** Use `on-colour` when the button sits on a coloured panel. */
  tone?: "default" | "on-colour";
  onConfirm: () => void;
}

/**
 * Accessible permanent-delete button guarded by a HeroUI v3 AlertDialog confirmation.
 */
export function ConfirmDeleteButton({
  itemName,
  itemKind,
  isPending = false,
  isDisabled = false,
  tone = "default",
  onConfirm,
}: ConfirmDeleteButtonProps) {
  return (
    <AlertDialog>
      <Button
        size="sm"
        variant="ghost"
        aria-label={`Delete ${itemName}`}
        isPending={isPending}
        isDisabled={isDisabled}
        className={
          tone === "on-colour"
            ? "text-foreground hover:bg-background/50"
            : "text-muted hover:text-danger"
        }
      >
        {({ isPending: pending }) =>
          pending ? (
            <>
              <InlineSpinner />
              <span className="sr-only">Deleting…</span>
            </>
          ) : (
            "Delete"
          )
        }
      </Button>

      <AlertDialog.Backdrop>
        <AlertDialog.Container>
          <AlertDialog.Dialog className="sm:max-w-md">
            <AlertDialog.CloseTrigger />
            <AlertDialog.Header>
              <AlertDialog.Icon status="danger" />
              <AlertDialog.Heading>
                Delete this {itemKind}?
              </AlertDialog.Heading>
            </AlertDialog.Header>
            <AlertDialog.Body>
              <p className="text-muted">
                This will permanently delete{" "}
                <strong className="font-semibold text-foreground">
                  {itemName}
                </strong>
                . You can’t undo this.
              </p>
            </AlertDialog.Body>
            <AlertDialog.Footer>
              <Button slot="close" variant="tertiary">
                Cancel
              </Button>
              <Button
                slot="close"
                variant="danger"
               
                onPress={onConfirm}
              >
                Delete {itemKind}
              </Button>
            </AlertDialog.Footer>
          </AlertDialog.Dialog>
        </AlertDialog.Container>
      </AlertDialog.Backdrop>
    </AlertDialog>
  );
}
