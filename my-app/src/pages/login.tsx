// "use client";

// import { useEffect } from "react";
// import { createClient } from "@supabase/supabase-js";
// import { ThemeSupa, Auth } from "@supabase/auth-ui-react";
// import { useRouter } from "next/navigation";

// const supabase = createClient(
//     process.env.SUPABASE_URL,
//     process.env.SUPABASE_KEY
// );

// const AuthUI = () => {
//     const router = useRouter();
//     useEffect(() => {
//     const checkSession = async () => {
//         const { data } = await supabase.auth.getSession();
//         if (data.session) {
//         router.push("/dashboard");
//         }
//     };
//     checkSession();
//     }, []);

//     useEffect(() => {
//     const { data: { subscription } } = supabase.auth.onAuthStateChange((event) => {
//         if (event === "SIGNED_IN") {
//         router.push("/dashboard");
//         }
//     });

//     return () => subscription.unsubscribe(); // cleanup
//     }, []);

//     return (
//     <div className="auth">
//         <Auth
//         supabaseClient={supabase}
//         appearance={{ theme: ThemeSupa }}
//         theme="light"
//         providers={["github", "twitter"]}
//         view="sign_in"
//         />
//     </div>
//     );
// };

// export default AuthUI;