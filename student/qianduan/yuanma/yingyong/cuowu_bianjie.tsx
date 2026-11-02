import { ErrorView } from "@/gongxiang/jichu/fankui";
import React from "react";

export class Boundary extends React.Component<
  { children: React.ReactNode },
  { error: Error | null }
> {
  state = { error: null as Error | null };
  static getDerivedStateFromError(error: Error) {
    return { error };
  }
  render() {
    return this.state.error ? (
      <ErrorView
        error={new Error("界面遇到异常，请重新载入。")}
        retry={() => window.location.reload()}
      />
    ) : (
      this.props.children
    );
  }
}
