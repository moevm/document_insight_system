import {collect_values_if_possible, hash} from "./general";

import '../styles/login.css';

$("#login_button").click(async () => {
    const params = collect_values_if_possible("login_text_field", "password_text_field");

    if (!params) {
        console.log("Params not collected!");
        return;
    }

    const post_data = {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({
            username: params["login_text_field"],
            password_hash: hash(params["password_text_field"])
        })
    };

    const name = await (await fetch("/login/", post_data)).text();
    console.log("User " + name + " was" + (name === "" ? " not" : "") + " logged in");
    if (name === "") $("#login_text_field").toggleClass("is-invalid", true);
    else {
        const next = new URLSearchParams(window.location.search).get('next') || '';
        window.location.href = /^\/results\/[a-f0-9]{24}$/i.test(next) ? next + window.location.hash : '/check_list/';
    }
});
