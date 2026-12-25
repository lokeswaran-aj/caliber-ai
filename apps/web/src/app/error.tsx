"use client";

import { BrandMark } from "@/components/brand-mark";
import { Alert, Button, Card } from "@heroui/react";
import { buttonVariants } from "@heroui/styles";
import Link from "next/link";
import { useEffect } from "react";

interface RootErrorProps {
  error: Error & { digest?: string };
  retry: () => void;
}

export default function RootError({ error, retry }: RootErrorProps) {
  useEffect(() => {
    console.error("Unhandled route error:", error);
  }, [error]);

  return (
    <div className="flex min-h-screen flex-col bg-background">
      <header className="mx-auto flex w-full max-w-5xl items-center justify-between px-4 py-6 sm:px-6">
        <BrandMark />
      </header>

      <main className="mx-auto flex w-full max-w-md flex-1 flex-col justify-center px-4 pb-16 pt-4 sm:px-6">
        <Card className="w-full p-2 sm:p-3">
          <Card.Header className="gap-1.5 pb-2">
            <h1 className="text-xl font-semibold tracking-tight text-foreground">
              Something went wrong
            </h1>
            <Card.Description>
              We hit a temporary problem loading this page.
            </Card.Description>
          </Card.Header>

          <Card.Content className="space-y-4 pt-2">
            <Alert status="danger" role="alert">
              <Alert.Indicator />
              <Alert.Content>
                <Alert.Title>Service temporarily unavailable</Alert.Title>
                <Alert.Description>
                  Please try again in a moment. If the issue persists, confirm
                  your connection and reload.
                </Alert.Description>
              </Alert.Content>
            </Alert>

            <div className="flex flex-wrap items-center gap-3">
              <Button variant="primary" onPress={retry}>
                Try again
              </Button>
              <Link
                href="/"
                className={buttonVariants({ variant: "outline" })}
              >
                Back to home
              </Link>
            </div>
          </Card.Content>
        </Card>
      </main>
    </div>
  );
}
