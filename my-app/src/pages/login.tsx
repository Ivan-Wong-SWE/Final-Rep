"use client";

import { useEffect } from "react";
import { createClient } from "@supabase/supabase-js";
import { Auth } from "@supabase/auth-ui-react";
import { ThemeSupa } from "@supabase/auth-ui-shared";
import { useRouter } from "next/router";

const supabase = createClient(
    process.env.NEXT_PUBLIC_SUPABASE_URL!,
    process.env.NEXT_PUBLIC_SUPABASE_KEY!
);

const AuthUI = () => {
  const router = useRouter();
  useEffect(() => {
  const checkSession = async () => {
    const { data } = await supabase.auth.getSession();
        if (data.session) {
          router.push("/dashboard");
        }
    };
    checkSession();
  }, [router]);

  useEffect(() => {
    const { data: { subscription } } = supabase.auth.onAuthStateChange((event) => {
      if (event === "SIGNED_IN") {
        router.push("/dashboard");
      }
    });

    return () => subscription.unsubscribe(); // cleanup
  }, [router]);

  return (
    <div className="auth">
      <Auth
      supabaseClient={supabase}
      appearance={{ theme: ThemeSupa }}
      theme="light"
      providers={["github", "twitter"]}
      view="sign_in"
      />
    </div>
  );
};

export default AuthUI;