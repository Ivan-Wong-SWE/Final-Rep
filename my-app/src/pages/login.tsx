import { useEffect } from "react";
import { createClient } from "@supabase/supabase-js";
import { Auth } from "@supabase/auth-ui-react";
import { ThemeSupa } from "@supabase/auth-ui-shared";
import { useNavigate } from "react-router-dom";


const AuthUI = () => {
  const navigate = useNavigate();
  const supabase = createClient(
      process.env.REACT_APP_SUPABASE_URL!,
      process.env.REACT_APP_SUPABASE_KEY!
  );
  console.log(process.env.REACT_APP_SUPABASE_URL);
  console.log(process.env.REACT_APP_SUPABASE_KEY);
  useEffect(() => {
  const checkSession = async () => {
    const { data } = await supabase.auth.getSession();
        if (data.session) {
          navigate("/dashboard");
        }
    };
    checkSession();
  }, [navigate, supabase]);

  useEffect(() => {
    const { data: { subscription } } = supabase.auth.onAuthStateChange((event) => {
      if (event === "SIGNED_IN") {
        navigate("/dashboard");
      }
    });

    return () => subscription.unsubscribe(); // cleanup
  }, [navigate, supabase]);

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